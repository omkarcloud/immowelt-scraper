"""immowelt transport: curl_cffi (impersonate chrome) on www.immowelt.de,
with a DataDome cookie a real browser earns for everything but two calls.

www.immowelt.de sits behind DataDome. What each surface needs (pod probes
2026-12-02, notes/config/immowelt.md):

  no cookie, the server's own address
      POST /search-mfe-bff/v1/count            totals of a search
      POST /search-mfe-bff/autocomplete        place lookup
  no cookie, a German residential exit that lets the page in
      GET  /expose/<id>, /projekte/expose/<id> a listing / project page
  the browser-earned `datadome` cookie, a German residential exit
      POST /api/apps/home/search-classifieds   the ids of one search page
      GET  /classifiedList/<ids>               the cards of up to 60 ids
      GET  /profil/<id>                        an agency page
      POST /directory-page/bff/v1/api/…        the agency directory
      GET  /intermediary-profile/bff/v1/api/…  an agency's listing ids
      POST /api/apps/home/market-insights/details   price figures

Listing pages ride NO cookie: with the box's identity (a Linux Chrome's
user-agent) /expose/<id> is refused on every exit (pod probe 2026-12-02:
0 of 2, the agency and project pages 2 of 2), while a plain chrome session
is let in by about six German residential addresses in ten (6 of 10 that
day, 10 of 12 on 2026-11-28). An address that lets one page in lets the
next ones in (4 of 4 on each), one that refuses keeps refusing; so a
thread keeps its page session while it works and takes a fresh exit on a
refusal, IMMOWELT_PAGE_EXITS exits per request (a refusal answers in half
a second).

The identity (recipes/immowelt.py mints it on the browser box): the cookie
jar and the browser's own user-agent, client hints and language, replayed
here on the SAME sticky exit the mint went through. The cookie is bound to
that user-agent, and address changes kill it (three addresses inside 30 s
did), so one identity lives on one exit; it is replaced at
IMMOWELT_IDENTITY_MAX_AGE (the site honours a cookie for about 55 minutes)
or on the first refusal, whichever comes first. One identity serves every
request thread (identity_pool.Pool, shared): 210 calls on one cookie met no
refusal and no rate limit.

A refusal is HTTP 403 with DataDome's captcha link (JSON calls) or its
small interstitial page (documents). A request that is merely wrong (an
unknown sort, a page past 10,000 rows) answers HTTP 500 and leaves the
cookie alive, so the schemas keep such input out.

Every call goes out as the site's own page sends it (the header sets
below, captured 2026-11-28); user-agent, client hints, Accept-Language and
cookies come from the identity, or from the session for the two open calls.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  ImmoweltUpstreamError  transport failure / 5xx / box unavailable  - retryable
  ImmoweltBlocked        DataDome 403 / a mint that did not pass     - retryable on a new identity
  ImmoweltBadRequest     upstream 400                                - never retried
  ImmoweltNotFound       410 listing, 404 agency                     - never retried
"""
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import browser_client
import config
import egress
import identity_pool
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import retry, sessions

from immowelt.refs import SITE, is_uuid

BOX_SITE = "immowelt"              # recipes/immowelt.py
IMPERSONATE = "chrome"
JSON_TIMEOUT = 25
PAGE_TIMEOUT = 45                  # a listing page is about 0.7 MB
DIRECTORY = SITE + "/directory-page/bff/v1/api"
PROFILE_BFF = SITE + "/intermediary-profile/bff/v1/api"
STATE_MARKER = "__UFRN_LIFECYCLE_SERVERREQUEST__"
DATADOME_MARKERS = ("captcha-delivery.com", "var dd=")

# ---- the header set of each kind of call, as the site's pages send them -------------------
# (samples of 2026-11-28: the home page's search and card calls, the search
# page's count call, a listing page's own navigation.) user-agent, the
# sec-ch-ua hints, accept-language, accept-encoding and cookies are left out:
# the identity (or the session) sets them.
_XHR = {"priority": "u=1, i", "sec-ch-device-memory": "32", "sec-fetch-dest": "empty",
        "sec-fetch-mode": "cors", "sec-fetch-site": "same-origin"}
SEARCH_HEADERS = {"accept": "application/json", "content-type": "application/json", "origin": SITE,
                  "referer": SITE + "/", **_XHR}
CARDS_HEADERS = {"accept": "*/*", "referer": SITE + "/", "x-language": "de", **_XHR}
COUNT_HEADERS = {"accept": "application/json, text/plain, */*", "content-type": "application/json",
                 "origin": SITE, "referer": SITE + "/classified-search", **_XHR}
PAGE_HEADERS = {
    "accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,image/avif,image/webp,"
               "image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"),
    "priority": "u=0, i", "sec-fetch-dest": "document", "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none", "sec-fetch-user": "?1", "upgrade-insecure-requests": "1"}
# No page was seen making these three; they take the headers of the nearest call a page does make.
DIRECTORY_HEADERS = {"accept": "*/*", "content-type": "application/json", "origin": SITE,
                     "referer": SITE + "/makler-directory/suche", **_XHR}
PROFILE_BFF_HEADERS = {"accept": "*/*", **_XHR}


class ImmoweltUpstreamError(UpstreamError):
    """Transport failure / 5xx / the browser box is not available - retryable."""


class ImmoweltBlocked(ImmoweltUpstreamError, Blocked):
    """DataDome refused the identity (403), or no mint passed - retryable on a new identity."""


class ImmoweltBadRequest(BadRequest):
    """Upstream 400 - never retried."""


class ImmoweltNotFound(NotFound):
    """The listing or the agency does not exist - never retried."""


_local = threading.local()


# ---- the two open calls: no cookie -----------------------------------------------------------

def _open_session():
    return sessions.thread_session(_local, lambda: egress.exit_session(config.IMMOWELT_OPEN_EXIT,
                                                                       impersonate=IMPERSONATE))


def _drop_open_session():
    sessions.drop(_local)


def _retrying(fn):
    return retry.run(fn, config, ImmoweltUpstreamError, lambda e: _drop_open_session())


def _open_post(url, body, label):
    def once():
        try:
            resp = _open_session().post(url, data=json.dumps(body), headers=COUNT_HEADERS, timeout=JSON_TIMEOUT)
        except Exception as e:
            raise ImmoweltUpstreamError(f"request failed: {type(e).__name__}: {e}")
        return _json(resp, label)
    return _retrying(once)


# ---- the identity ------------------------------------------------------------------------------

def _mint(key, hint):
    """The pool's mint function: a DataDome cookie from the box on a fresh
    sticky German exit, IMMOWELT_MINT_ATTEMPTS exits (an exit the box could
    not clear the interstitial on is a BoxRefused: the next draws another)."""
    last = None
    started = time.monotonic()
    for attempt in range(1, config.IMMOWELT_MINT_ATTEMPTS + 1):
        # The cookie is replayed from the address it was minted on. The service's browser is
        # another machine (the box), so its knob names a proxy exit both share; with no exit
        # (None / "direct") the browser and curl both leave from this machine's own address,
        # which holds where the browser runs in this process (the open-source copy).
        proxy = egress.exit_proxy(config.IMMOWELT_EXIT)
        if not proxy and config.IMMOWELT_EXIT not in (None, "direct"):
            raise ImmoweltUpstreamError(f"immowelt: IMMOWELT_EXIT {config.IMMOWELT_EXIT!r} names no exit "
                                        f"this process can use")
        try:
            ident = browser_client.mint(BOX_SITE, proxy=proxy)
        except browser_client.BoxUnavailable as e:
            raise ImmoweltUpstreamError(f"browser box unavailable for the cookie mint: {e}")
        except browser_client.BoxRefused as e:
            last = e
            continue
        if not any(c.get("name") == "datadome" for c in ident.get("cookies") or []) or not ident.get("user_agent"):
            last = RuntimeError("the box answered without a datadome cookie or a user-agent")
            continue
        print(f"immowelt: cookie minted in {time.monotonic() - started:.1f}s (attempt {attempt}, "
              f"exit {ident.get('exit_ip')})")
        return identity_pool.Identity(ident, exit=proxy,
                                      expires_at=time.time() + config.IMMOWELT_IDENTITY_MAX_AGE)
    raise ImmoweltBlocked(f"the cookie mint did not pass on the browser box "
                          f"({config.IMMOWELT_MINT_ATTEMPTS} exits): {last}")


_identities = identity_pool.Pool(BOX_SITE, _mint,
                                 max_age=lambda: config.IMMOWELT_IDENTITY_MAX_AGE,
                                 mints_per_minute=lambda: config.IMMOWELT_MINTS_PER_MINUTE)


def _identity(replace=None):
    try:
        return _identities.get(replace=replace) if replace is not None else _identities.get()
    except identity_pool.MintBudgetExceeded as e:
        raise ImmoweltBlocked(str(e))


def identity_status():
    """For logs and tests: the pool's counters for the current identity."""
    return _identities.stats()


def _exit_session(ident):
    """The thread's curl session on the identity's exit: every thread shares
    the identity and its sticky exit, each over its own connection. Built
    again when the identity (and so the exit) changed."""
    if getattr(_local, "exit_session", None) is None or getattr(_local, "exit_url", None) != ident.exit:
        _drop_exit_session()
        _local.exit_session = sessions.curl_session(IMPERSONATE, proxy=ident.exit)
        _local.exit_url = ident.exit
    return _local.exit_session


def _drop_exit_session():
    sessions.close_quietly(getattr(_local, "exit_session", None))
    _local.exit_session = None
    _local.exit_url = None


def _refused(resp):
    if resp.status_code != 403:
        return False
    text = resp.text or ""
    return "x-datadome" in {k.lower() for k in resp.headers.keys()} or any(m in text for m in DATADOME_MARKERS)


def _send(method, url, headers, label, body=None, timeout=JSON_TIMEOUT, unknown=None):
    """One request with the shared identity -> the response. A refusal
    retires the identity (once, however many threads met it) and the next
    attempt rides the new one on its own exit; a transport failure is
    retried on a fresh connection. `unknown` is the not-found message of a
    call the site answers with HTTP 500 when it does not know the place it
    was given (the agency directory, the price figures; an Austrian place
    has no price figures): said at once, not retried (2026-12-02: 500 on
    every try for AD08DE99999999 and for every Austrian place)."""
    last = None
    refused = None
    for attempt in range(1, config.MAX_RETRIES + 1):
        ident = _identity(replace=refused)
        refused = None
        box = ident.value
        sent = browser_client.headers_for(box, **headers)
        sent["cookie"] = browser_client.cookie_header(box)
        try:
            sess = _exit_session(ident)
            # The identity's cookies travel in the header: the session keeps none of its own, or a
            # cookie the site set on an earlier identity would be sent beside the new one.
            sess.cookies.clear()
            resp = sess.request(method, url, headers=sent, timeout=timeout, allow_redirects=True,
                                data=json.dumps(body) if body is not None else None)
        except Exception as e:
            last = ImmoweltUpstreamError(f"request failed: {type(e).__name__}: {e}")
            _drop_exit_session()
            if attempt < config.MAX_RETRIES:
                time.sleep(config.RETRY_BACKOFF * attempt)
            continue
        if _refused(resp):
            _identities.retire(ident)
            _drop_exit_session()
            refused = ident
            last = ImmoweltBlocked(f"DataDome refused the identity for {label} (HTTP 403)")
            continue
        if resp.status_code == 500 and unknown:
            raise ImmoweltNotFound(unknown)
        if resp.status_code >= 500 or resp.status_code == 403:
            last = ImmoweltUpstreamError(f"HTTP {resp.status_code} for {label}")
            _drop_exit_session()
            if attempt < config.MAX_RETRIES:
                time.sleep(config.RETRY_BACKOFF * attempt)
            continue
        return resp
    raise last


def _json(resp, label, empty=None):
    status = resp.status_code
    if status == 204:
        return empty
    if status == 400:
        raise ImmoweltBadRequest(_message(resp) or f"immowelt refused the request for {label}")
    if status in (404, 410):
        raise ImmoweltNotFound(f"{label} not found")
    if status in (403, 429):
        raise ImmoweltBlocked(f"HTTP {status} for {label}")
    if status != 200:
        raise ImmoweltUpstreamError(f"HTTP {status} for {label}")
    try:
        return resp.json()
    except Exception:
        raise ImmoweltUpstreamError(f"non-JSON answer for {label}: {(resp.text or '')[:120]!r}")


def _message(resp):
    try:
        message = resp.json().get("message")
    except Exception:
        return None
    return "; ".join(message) if isinstance(message, list) else message


# ---- search ------------------------------------------------------------------------------------

def fetch_count(criteria, projects=False):
    """Total of a search (no cookie needed). The count service wants a
    property type and refuses a key it does not know (HTTP 400)."""
    url = SITE + ("/search-mfe-bff/project/v1/count" if projects else "/search-mfe-bff/v1/count")
    data = _open_post(url, {"criteria": criteria, "aggregationCountCriteria": []}, "the search count")
    return (data or {}).get("totalCount")


def fetch_search_ids(criteria, page, size, order, projects=False):
    """The ids of one search page, in the site's order. An empty page (no
    result, or past the end) is HTTP 204 with no body -> []."""
    body = {"searchType": "project" if projects else "classified",
            "searchModel": {"criteria": criteria, "paging": {"page": page, "size": size, "order": order}},
            "includeTracking": True}
    resp = _send("POST", SITE + "/api/apps/home/search-classifieds", SEARCH_HEADERS, "the search", body=body)
    return _json(resp, "the search", empty=[]) or []


def fetch_cards(ids):
    """The cards of up to refs.BATCH_MAX ids. Unknown ids are left out by the site.

    The site reads one kind of id a call: asked for Online-IDs and uuids
    together, it leaves the uuids out (2026-12-02: 25QFPXFTKPKW with
    cb920bd8-3f6c-4bf9-b8f5-3cfb3bd7b89f -> one card), so each kind goes in
    its own call. The caller puts the cards back in the order asked."""
    if not ids:
        return []
    short = [i for i in ids if not is_uuid(i)]
    uuids = [i for i in ids if is_uuid(i)]
    return [card for group in (short, uuids) if group for card in _cards(group)]


def _cards(ids):
    """One card call. An Online-ID the site cannot read makes it refuse the
    whole call (HTTP 400 "Invalid …", 2026-12-02: 2ZZZZZZZZZZZ beside a
    real id): the call is split in halves until the bad ids stand alone,
    and those are left out like any unknown id."""
    resp = _send("GET", f"{SITE}/classifiedList/{','.join(ids)}", CARDS_HEADERS, "the listing cards",
                 timeout=PAGE_TIMEOUT)
    if resp.status_code == 400:
        if len(ids) == 1:
            return []
        half = len(ids) // 2
        return _cards(ids[:half]) + _cards(ids[half:])
    return _json(resp, "the listing cards", empty=[]) or []


def fetch_autocomplete(text, country=None, limit=10):
    """Places matching a text (no cookie needed). `country` "AT" asks for Austrian places."""
    body = {"text": text, "limit": limit, "locale": "de"}
    if country:
        body["country"] = country.upper()
    return _open_post(SITE + "/search-mfe-bff/autocomplete", body, "the place lookup") or []


# ---- pages -------------------------------------------------------------------------------------

def _page(url, label):
    """A document with its state object. A listing that is gone answers
    HTTP 410 and an unknown agency 404, each with the site's error page:
    not-found, said at once. A page without the state is retried."""
    last = None
    for attempt in range(1, config.MAX_RETRIES + 1):
        resp = _send("GET", url, PAGE_HEADERS, label, timeout=PAGE_TIMEOUT)
        if resp.status_code in (404, 410):
            raise ImmoweltNotFound(f"{label[0].upper()}{label[1:]} not found on immowelt: it does not exist "
                                   f"or is no longer online.")
        if resp.status_code != 200:
            last = ImmoweltUpstreamError(f"HTTP {resp.status_code} for {label}")
            continue
        text = resp.text or ""
        if STATE_MARKER in text:
            return text
        last = ImmoweltUpstreamError(f"page without its data for {label} ({len(text)} bytes)")
        _drop_exit_session()
    raise last


def _page_session():
    """The thread's cookie-less session for listing pages, on its own German
    exit, announcing that exit's language: a German exit that announces
    en-US is refused (0 of 5 from the pod, de-DE 4 of 5, 2026-11-28). The
    language is read off the exit itself (egress.exit_profile), so a proxy
    URL that names no country is looked up too."""
    if getattr(_local, "page_session", None) is None:
        proxy = egress.exit_proxy(config.IMMOWELT_PAGE_EXIT)
        sess = egress.exit_session(proxy or config.IMMOWELT_PAGE_EXIT, impersonate=IMPERSONATE)
        language = egress.exit_profile(proxy).accept_language if proxy else None
        _local.page_session = sessions.speaking(sess, language) if language else sess
    return _local.page_session


def _drop_page_session():
    sessions.close_quietly(getattr(_local, "page_session", None))
    _local.page_session = None


def fetch_listing_page(path):
    """/expose/<id> or /projekte/expose/<id> (refs.resolve_property), with
    no cookie, on an exit that lets the page in. A short id redirects to
    the uuid link, a project's id to /projekte/expose/. HTTP 410 (a listing
    that is gone or never was) is not-found, said at once."""
    ident = path.rsplit("/", 1)[-1]
    label, url = f"listing {ident}", f"{SITE}/{path}"
    last = None
    for attempt in range(1, config.IMMOWELT_PAGE_EXITS + 1):
        try:
            resp = _page_session().get(url, headers=PAGE_HEADERS, timeout=PAGE_TIMEOUT, allow_redirects=True)
        except Exception as e:
            last = ImmoweltUpstreamError(f"request failed: {type(e).__name__}: {e}")
            _drop_page_session()
            continue
        if resp.status_code in (404, 410):
            raise ImmoweltNotFound(f"Listing {ident} not found on immowelt: it does not exist or is no longer online.")
        if resp.status_code in (403, 429):
            last = ImmoweltBlocked(f"HTTP {resp.status_code} for {label}")
            _drop_page_session()               # this address is refused: the next try rides a fresh one
            continue
        text = resp.text or ""
        if resp.status_code == 200 and STATE_MARKER in text:
            return text
        last = ImmoweltUpstreamError(f"HTTP {resp.status_code} for {label}" if resp.status_code != 200
                                     else f"page without its data for {label} ({len(text)} bytes)")
        _drop_page_session()
    if isinstance(last, ImmoweltBlocked):
        text = _page_with_identity(url, ident)
        if text:
            return text
    raise last


def _page_with_identity(url, ident_label):
    """One listing page with the browser's cookie and headers, on the
    identity's own exit, after every plain try was refused. Where the
    browser runs on the same machine (the open-source copy) this lets the
    page in: a laptop Chrome's cookie passed 10 of 10 listing pages
    (2026-11-28). The box's identity is refused on listing pages (0 of 2,
    2026-12-02), so a refusal here retires nothing: the identity still
    serves every JSON call. None when the page did not come back."""
    ident = _identity()
    box = ident.value
    sent = browser_client.headers_for(box, **PAGE_HEADERS)
    sent["cookie"] = browser_client.cookie_header(box)
    try:
        sess = _exit_session(ident)
        sess.cookies.clear()
        resp = sess.get(url, headers=sent, timeout=PAGE_TIMEOUT, allow_redirects=True)
    except Exception:
        _drop_exit_session()
        return None
    if resp.status_code in (404, 410):
        raise ImmoweltNotFound(f"Listing {ident_label} not found on immowelt: it does not exist or is no longer online.")
    text = resp.text or ""
    return text if resp.status_code == 200 and STATE_MARKER in text else None


def fetch_agency_page(agency):
    return _page(f"{SITE}/profil/{agency}", f"agency {agency}")


# ---- agencies ----------------------------------------------------------------------------------

def fetch_agencies(place=None, lat=None, lng=None, radius_km=None, page=1, size=30):
    """One page of the agency directory, by place id or around a point. The service counts pages from 0."""
    pagination = {"page": page - 1, "pageSize": size}
    unknown = None
    if place:
        url, body = DIRECTORY + "/searchByPlaceId", {"portal": "ImmoWelt", "placeId": place.lower(),
                                                      "pagination": pagination}
        unknown = f"No place on immowelt has the id {place}: find a place's id with /locations/search."
    else:
        url, body = DIRECTORY + "/search", {"portal": "ImmoWelt", "point": {"lat": lat, "lon": lng},
                                            "distance": f"{radius_km:g}km", "pagination": pagination}
    return _json(_send("POST", url, DIRECTORY_HEADERS, "the agency directory", body=body, unknown=unknown),
                 "the agency directory", empty={}) or {}


def _profile_bff(path, agency, label):
    headers = dict(PROFILE_BFF_HEADERS, referer=f"{SITE}/profil/{agency}")
    return _json(_send("GET", PROFILE_BFF + path, headers, label), label, empty={}) or {}


def fetch_agency_counts(customer_id, agency):
    """{forRent, forSale, sold, rented, newBuild} of an agency (its numeric customer id, from its page)."""
    return _profile_bff(f"/count-properties/{customer_id}?acceptLanguage=de&brand=immowelt", agency,
                        f"the listing counts of agency {agency}")


def fetch_agency_property_ids(customer_id, agency, status):
    """Every listing of an agency in one status, as the site's own page asks for them: one call, all ids."""
    data = _profile_bff(f"/properties/{customer_id}?acceptLanguage=de&brand=immowelt&propertyStatus={status}"
                        f"&pageSize=3000", agency, f"the listings of agency {agency}")
    return data.get("properties") or []


# ---- prices ------------------------------------------------------------------------------------

def fetch_market(place):
    """Price figures of a place: any German place (a city, a district, a
    state, Germany). A place the site does not know, and every Austrian
    place, answers HTTP 500: not-found."""
    resp = _send("POST", SITE + "/api/apps/home/market-insights/details", SEARCH_HEADERS,
                 f"the prices of {place}", body={"placeId": place},
                 unknown=f"immowelt has no price figures for {place}: it has them for German places "
                         f"(find a place's id with /locations/search).")
    return _json(resp, f"the prices of {place}", empty={}) or {}
