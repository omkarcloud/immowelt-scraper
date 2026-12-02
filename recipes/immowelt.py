"""immowelt (immowelt/fetch.py): the box only EARNS a DataDome cookie; GKE
replays it over curl on www.immowelt.de, where every data call lives.

www.immowelt.de sits behind DataDome (CloudFront in front). Its JSON calls
(the search ids, the listing cards, the agency directory, the agency's
listings, the price figures) answer a request without a browser-earned
`datadome` cookie with HTTP 403 and a captcha link. A search page
(/classified-search) is challenged on every visit: the first document is
HTTP 403 with DataDome's device-check interstitial, the interstitial's
script clears by itself (no captcha) and reloads the page, and the
`datadome` cookie the browser holds then passes every JSON call and the
agency pages over plain curl. Listing pages (/expose/<id>) are the
exception: with this cookie and the box browser's user-agent they are
refused (pod probe 2026-12-02), so immowelt/fetch.py sends them with no
cookie on German residential exits that let them in.

What the cookie is bound to (research 2026-11-28 and 2026-12-02, a headed
Chrome on a laptop through German residential exits, replays from the GKE
pod):
  the user-agent   a second platform's user-agent passed once, then the
                   cookie was dead: GKE replays with the minting browser's
                   own (browser_client.headers_for)
  the address      one address is fine for the cookie's whole life (210
                   calls on one); three addresses inside 30 s killed one,
                   seven inside 4 minutes another: GKE replays on the SAME
                   sticky German exit it sends here
  the language     a German exit announcing en-US is refused (0 of 5 from
                   the pod), de-DE passes: the browser takes its language
                   from the exit by itself
  about 55 min     alive at 52 minutes, dead at 56 (one call every 4 min)

The seed is a search page and not the home page: the home page sometimes
loads without the interstitial, and the cookie of such a visit is refused
by the JSON calls. The mint is done when the real search page is in (its
state object is in the document), not when the cookie first appears: the
403 itself already sets a `datadome` cookie, the refused one.

Measured 2026-11-28 / 2026-12-02 on a laptop's headed Chrome through German
residential exits: 18 of 19 visits cleared the interstitial with no captcha.

Trackers are blocked by host to keep the exit's traffic low; images, fonts
and scripts are left alone (blocking resource types is something DataDome's
device check can see)."""
import time

from browser_worker.types import CookieMint

SEED = ("https://www.immowelt.de/classified-search"
        "?distributionTypes=Rent&estateTypes=Apartment&locations=AD08DE8634")
COOKIE = "datadome"
# DataDome's interstitial / captcha page: its config object, its frame host,
# the "enable JS" copy.
DD_MARKERS = ("var dd=", "captcha-delivery", "please enable js")
# The real page carries its state object; the challenge page is under 2 KB.
PAGE_MARKER = "__UFRN_"
PAGE_MIN_CHARS = 100000
SETTLE = 2.0                          # seconds after the real page is in, for DataDome's own tag to report
TRACKERS = ("googletagmanager.com", "doubleclick.net", "googlesyndication.com", "googleadservices.com",
            "adtrafficquality.google", "amazon-adsystem.com", "usercentrics.eu", "google-analytics.com",
            "id5-sync.com", "criteo.com", "adnxs.com", "rubiconproject.com", "pubmatic.com", "mapbox.com")


class Immowelt(CookieMint):
    name = "immowelt"
    headless = False
    variants = {"": SEED}
    wait_for_cookie = COOKIE
    challenge_markers = DD_MARKERS
    block_hosts = TRACKERS
    browserforge = False
    require_challenge = False         # the page that loads at once still counts: passed() reads the document
    referer = "https://www.immowelt.de/"
    timeout = 60                      # the interstitial took 3 to 10 s on the laptop
    poll = 0.5
    ttl_seconds = 45 * 60             # the cookie was alive at 52 minutes and dead at 56

    def market_country(self, variant, url=None):
        return "de"

    def passed(self, cookies, driver):
        if COOKIE not in cookies:
            return False
        try:
            frames = driver.content_frames()
            html = (frames[0] if frames else "") or ""
        except Exception:
            return False
        if len(html) < PAGE_MIN_CHARS or PAGE_MARKER not in html:
            return False
        low = html[:3000].lower()
        return not any(m in low for m in DD_MARKERS)

    @staticmethod
    def identity(driver, origin):
        # The cookies are read AFTER the settle: DataDome's tag on the real
        # page may write a newer value than the interstitial's. The
        # interstitial also reloads the page by itself, and reading the
        # user-agent in the middle of a navigation fails ("Execution context
        # was destroyed"): read it again.
        time.sleep(SETTLE)
        for attempt in range(4):
            try:
                return CookieMint.identity(driver, origin)
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(0.5)

    def tokens(self, cookies, driver):
        try:
            fresh = {c["name"]: c["value"] for c in driver.call(lambda page: page.context.cookies(SEED))}
        except Exception:
            fresh = cookies
        return {COOKIE: fresh.get(COOKIE) or cookies[COOKIE]}


RECIPE = Immowelt
