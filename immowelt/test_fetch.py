"""Offline tests for the immowelt transport: which calls carry the identity,
what a refusal does, how the answers are classified. No network: the
identity, the sessions and the open session are stand-ins."""
import json

import pytest

import config
import identity_pool
from immowelt import fetch


class Resp:
    def __init__(self, status=200, body=None, text=None, headers=None):
        self.status_code = status
        self.text = text if text is not None else (json.dumps(body) if body is not None else "")
        self.headers = headers or {}

    def json(self):
        return json.loads(self.text)


class Session:
    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def __init__(self, answers):
        self.answers = answers          # one queue for every session of a test
        self.headers = {}
        self.sent = []
        self.cookies = self
        self.cleared = 0

    def clear(self):
        self.cleared += 1

    def request(self, method, url, **kw):
        self.sent.append((method, url, kw))
        return self.answers.pop(0)

    def post(self, url, **kw):
        return self.request("POST", url, **kw)

    def close(self):
        pass


REFUSED = Resp(403, {"url": "https://geo.captcha-delivery.com/captcha/?initialCid=x"}, headers={"x-datadome": "protected"})


def _box(n):
    return {"cookies": [{"name": "datadome", "value": f"cookie{n}"}], "user_agent": f"UA/{n}",
            "client_hints": {"brands": [{"brand": "Google Chrome", "version": "156"}], "platform": "Linux"},
            "accept_language": "de-DE,de;q=0.9"}


@pytest.fixture
def world(monkeypatch):
    """One fake box (mints are counted) and one fake session per exit."""
    state = {"mints": 0, "sessions": {}, "answers": []}

    def mint(site, proxy=None, variant=""):
        state["mints"] += 1
        return _box(state["mints"])

    exits = iter(f"http://exit-{n}" for n in range(1, 50))
    monkeypatch.setattr(fetch.browser_client, "mint", mint)
    monkeypatch.setattr(fetch.egress, "exit_proxy", lambda knob: next(exits))
    monkeypatch.setattr(fetch.sessions, "curl_session",
                        lambda impersonate, proxy=None: state["sessions"].setdefault(proxy, Session(state["answers"])))
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    monkeypatch.setattr(config, "MAX_RETRIES", 3)
    fetch._identities.reset()
    fetch._drop_exit_session()
    yield state
    fetch._identities.reset()
    fetch._drop_exit_session()


def test_cookie_call_carries_the_identity_on_its_own_exit(world):
    world["answers"] += [Resp(200, ["A", "B"]), Resp(200, [{"id": "A"}])]
    assert fetch.fetch_search_ids({"x": 1}, 2, 30, "DateDesc") == ["A", "B"]
    assert fetch.fetch_cards(["A", "B"]) == [{"id": "A"}]
    assert world["mints"] == 1 and list(world["sessions"]) == ["http://exit-1"]      # one mint, one exit, both calls
    (method, url, kw), (method2, url2, kw2) = world["sessions"]["http://exit-1"].sent
    assert (method, url) == ("POST", "https://www.immowelt.de/api/apps/home/search-classifieds")
    assert json.loads(kw["data"]) == {"searchType": "classified", "searchModel": {
        "criteria": {"x": 1}, "paging": {"page": 2, "size": 30, "order": "DateDesc"}}, "includeTracking": True}
    headers = kw["headers"]
    assert headers["cookie"] == "datadome=cookie1" and headers["user-agent"] == "UA/1"
    assert headers["accept-language"] == "de-DE,de;q=0.9" and headers["sec-ch-ua-platform"] == '"Linux"'
    assert headers["accept"] == "application/json" and headers["origin"] == "https://www.immowelt.de"
    assert (method2, url2) == ("GET", "https://www.immowelt.de/classifiedList/A,B")
    assert kw2["headers"]["x-language"] == "de" and "content-type" not in kw2["headers"]
    assert world["sessions"]["http://exit-1"].cleared == 2          # the session never keeps a cookie of its own


def test_a_refusal_retires_the_identity_and_the_retry_rides_a_new_one(world):
    world["answers"] += [REFUSED, Resp(200, ["A"])]
    assert fetch.fetch_search_ids({}, 1, 30, "Default") == ["A"]
    assert world["mints"] == 2 and list(world["sessions"]) == ["http://exit-1", "http://exit-2"]
    assert world["sessions"]["http://exit-2"].sent[0][2]["headers"]["cookie"] == "datadome=cookie2"


def test_refused_on_every_identity_is_blocked(world):
    world["answers"] += [REFUSED, REFUSED, REFUSED]
    with pytest.raises(fetch.ImmoweltBlocked):
        fetch.fetch_cards(["A"])
    assert world["mints"] == 3


def test_an_empty_search_page_is_http_204(world):
    world["answers"] += [Resp(204)]
    assert fetch.fetch_search_ids({}, 400, 30, "Default") == []
    assert fetch.fetch_cards([]) == [] and world["mints"] == 1


def test_a_server_error_is_retried_without_a_new_identity(world):
    world["answers"] += [Resp(500, text="<html>Unbekannter Fehler</html>"), Resp(200, {"forRent": 3})]
    assert fetch.fetch_agency_counts("60362", "a" * 32) == {"forRent": 3}
    assert world["mints"] == 1


def test_a_place_the_site_does_not_know_is_not_found_at_once(world):
    # the price figures and the agency directory answer HTTP 500 for an unknown place id and for every
    # Austrian place's prices (2026-12-02): one request, no retry, a 404 with a message
    world["answers"] += [Resp(500, text="<html>Unbekannter Fehler aufgetreten</html>")]
    with pytest.raises(fetch.ImmoweltNotFound) as e:
        fetch.fetch_market("AD08DE99999999")
    assert "AD08DE99999999" in str(e.value) and "/locations/search" in str(e.value)
    world["answers"] += [Resp(500, text="<html>Unbekannter Fehler aufgetreten</html>")]
    with pytest.raises(fetch.ImmoweltNotFound) as e:
        fetch.fetch_agencies(place="AD08DE99999999")
    assert "No place on immowelt has the id AD08DE99999999" in str(e.value)
    assert len(world["sessions"]["http://exit-1"].sent) == 2 and world["mints"] == 1
    # around a point there is no place to be unknown: a 500 there is retried as before
    world["answers"] += [Resp(500, text="x"), Resp(200, {"data": []})]
    assert fetch.fetch_agencies(lat=48.137, lng=11.575, radius_km=5) == {"data": []}


def test_listing_pages_ride_no_cookie_and_a_fresh_exit_after_a_refusal(world, monkeypatch):
    page = "<html>" + fetch.STATE_MARKER + "</html>"
    made = []

    def exit_session(knob, impersonate="chrome"):
        made.append(Session(world["answers"]))
        return made[-1]

    monkeypatch.setattr(fetch.egress, "exit_session", exit_session)
    monkeypatch.setattr(config, "IMMOWELT_PAGE_EXITS", 3)
    fetch._drop_page_session()
    world["answers"] += [Resp(403, text="<html>captcha-delivery.com</html>"), Resp(200, text=page), Resp(200, text=page)]
    assert fetch.fetch_listing_page("expose/26WGF8GLS8BY") == page
    assert fetch.fetch_listing_page("projekte/expose/26CBB5926CHT") == page
    assert len(made) == 2 and world["mints"] == 0                 # the refused exit was replaced, the good one kept
    method, url, kw = made[1].sent[0]
    assert url == "https://www.immowelt.de/expose/26WGF8GLS8BY" and "cookie" not in kw["headers"]
    assert kw["headers"]["sec-fetch-dest"] == "document" and "user-agent" not in kw["headers"]
    world["answers"] += [Resp(410, text="<html>gone</html>")]
    with pytest.raises(fetch.ImmoweltNotFound) as e:
        fetch.fetch_listing_page("expose/26ZZZZZZZZZZ")
    assert "26ZZZZZZZZZZ" in str(e.value)
    # every plain try refused, and the browser's cookie refused too: blocked, and the identity is NOT retired
    world["answers"] += [Resp(403, text="x"), Resp(403, text="x"), Resp(403, text="x"),
                         Resp(403, text="<html>captcha-delivery.com</html>", headers={"x-datadome": "protected"})]
    with pytest.raises(fetch.ImmoweltBlocked):
        fetch.fetch_listing_page("expose/26WGF8GLS8BY")
    assert world["mints"] == 1 and fetch._identities.peek() is not None
    # every plain try refused, the browser's cookie lets the page in (the open-source copy's case)
    world["answers"] += [Resp(403, text="x"), Resp(403, text="x"), Resp(403, text="x"), Resp(200, text=page)]
    assert fetch.fetch_listing_page("expose/26WGF8GLS8BY") == page
    sent = world["sessions"][fetch._identities.peek().exit].sent[-1]      # the identity's own exit
    assert sent[1] == "https://www.immowelt.de/expose/26WGF8GLS8BY" and sent[2]["headers"]["cookie"] == "datadome=cookie1"
    assert sent[2]["headers"]["sec-fetch-dest"] == "document" and world["mints"] == 1
    fetch._drop_page_session()


def test_a_listing_page_announces_the_language_of_its_exit(world, monkeypatch):
    # a German exit that announces en-US is refused (2026-11-28): the page session speaks its exit's language
    made = []

    def exit_session(knob, impersonate="chrome"):
        made.append(Session(world["answers"]))
        return made[-1]

    class Profile:
        accept_language = "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7"

    monkeypatch.setattr(fetch.egress, "exit_session", exit_session)
    monkeypatch.setattr(fetch.egress, "exit_profile", lambda proxy: Profile)
    fetch._drop_page_session()
    world["answers"] += [Resp(200, text="<html>" + fetch.STATE_MARKER + "</html>")]
    fetch.fetch_listing_page("expose/26WGF8GLS8BY")
    assert made[0].headers["accept-language"].startswith("de-DE")
    fetch._drop_page_session()


def test_agency_page_rides_the_identity(world):
    page = "<html>" + fetch.STATE_MARKER + "</html>"
    world["answers"] += [Resp(200, text="<html>no data</html>"), Resp(200, text=page)]
    assert fetch.fetch_agency_page("a" * 32) == page
    sent = world["sessions"]["http://exit-1"].sent[-1]
    assert sent[1] == "https://www.immowelt.de/profil/" + "a" * 32 and sent[2]["headers"]["cookie"] == "datadome=cookie1"
    world["answers"] += [Resp(404, text="<html>Error 404</html>")]
    with pytest.raises(fetch.ImmoweltNotFound):
        fetch.fetch_agency_page("0" * 32)


def test_agency_calls(world):
    world["answers"] += [Resp(200, {"data": [], "metadata": {"total": 0}}), Resp(200, {"data": []}),
                         Resp(200, {"forRent": 1}), Resp(200, {"properties": [{"id": "A"}]})]
    fetch.fetch_agencies(place="AD08DE8634", page=3)
    fetch.fetch_agencies(lat=48.137, lng=11.575, radius_km=5, page=1)
    assert fetch.fetch_agency_counts("60362", "a" * 32) == {"forRent": 1}
    assert fetch.fetch_agency_property_ids("60362", "a" * 32, "for_rent") == [{"id": "A"}]
    sent = world["sessions"]["http://exit-1"].sent
    assert sent[0][1].endswith("/directory-page/bff/v1/api/searchByPlaceId")
    assert json.loads(sent[0][2]["data"]) == {"portal": "ImmoWelt", "placeId": "ad08de8634",
                                              "pagination": {"page": 2, "pageSize": 30}}     # pages count from 0
    assert json.loads(sent[1][2]["data"])["distance"] == "5km" and sent[1][1].endswith("/api/search")
    assert sent[2][1].endswith("/count-properties/60362?acceptLanguage=de&brand=immowelt")
    assert "propertyStatus=for_rent&pageSize=3000" in sent[3][1]
    assert sent[3][2]["headers"]["referer"] == "https://www.immowelt.de/profil/" + "a" * 32


def test_open_calls_send_no_cookie_and_mint_nothing(world, monkeypatch):
    open_session = Session([Resp(200, {"totalCount": 42}), Resp(200, [{"id": "AD08DE6345"}]),
                            Resp(400, {"message": ["criteria.estateTypes should not be empty"]})])
    monkeypatch.setattr(fetch, "_open_session", lambda: open_session)
    assert fetch.fetch_count({"a": 1}) == 42
    assert fetch.fetch_autocomplete("münch", "at") == [{"id": "AD08DE6345"}]
    with pytest.raises(fetch.ImmoweltBadRequest) as e:
        fetch.fetch_count({})
    assert "estateTypes" in str(e.value)
    assert world["mints"] == 0
    assert "cookie" not in open_session.sent[0][2]["headers"]
    assert json.loads(open_session.sent[1][2]["data"]) == {"text": "münch", "limit": 10, "locale": "de", "country": "AT"}
    assert open_session.sent[0][1].endswith("/search-mfe-bff/v1/count")


def test_a_mint_the_box_refuses_tries_the_next_exit(world, monkeypatch):
    calls = []

    def mint(site, proxy=None, variant=""):
        calls.append(proxy)
        if len(calls) < 3:
            raise fetch.browser_client.BoxRefused("challenge not cleared")
        return _box(9)

    monkeypatch.setattr(fetch.browser_client, "mint", mint)
    world["answers"] += [Resp(200, ["A"])]
    assert fetch.fetch_search_ids({}, 1, 30, "Default") == ["A"]
    assert calls == ["http://exit-1", "http://exit-2", "http://exit-3"]
    assert isinstance(fetch._identities.peek(), identity_pool.Identity)


def _sent_ids(world):
    return [url.rsplit("/", 1)[-1] for s in world["sessions"].values() for _, url, _ in s.sent]


def test_cards_ask_for_each_kind_of_id_in_its_own_call(world):
    # asked together, the site leaves the uuid out (2026-12-02: 25QFPXFTKPKW + cb920bd8-… -> one card)
    uuid = "cb920bd8-3f6c-4bf9-b8f5-3cfb3bd7b89f"
    world["answers"] += [Resp(200, [{"id": "25QFPXFTKPKW"}, {"id": "23R2Y9TMSU8X"}]), Resp(200, [{"id": "25HX6GGGWV75"}])]
    cards = fetch.fetch_cards(["25QFPXFTKPKW", uuid, "23R2Y9TMSU8X"])
    assert _sent_ids(world) == ["25QFPXFTKPKW,23R2Y9TMSU8X", uuid]
    assert [c["id"] for c in cards] == ["25QFPXFTKPKW", "23R2Y9TMSU8X", "25HX6GGGWV75"]


def test_an_id_the_site_cannot_read_is_left_out_not_the_whole_call(world):
    # 2026-12-02: 25HX6GGGWV75,2ZZZZZZZZZZZ -> HTTP 400 "An error occurred: Invalid …" for the whole call
    invalid = Resp(400, {"message": "An error occurred: Invalid id"})
    world["answers"] += [invalid, Resp(200, [{"id": "25HX6GGGWV75"}]), invalid]
    assert [c["id"] for c in fetch.fetch_cards(["25HX6GGGWV75", "2ZZZZZZZZZZZ"])] == ["25HX6GGGWV75"]
    assert _sent_ids(world) == ["25HX6GGGWV75,2ZZZZZZZZZZZ", "25HX6GGGWV75", "2ZZZZZZZZZZZ"]
    world["answers"] += [invalid]
    assert fetch.fetch_cards(["2ZZZZZZZZZZZ"]) == []
