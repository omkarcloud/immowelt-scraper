"""Offline tests for the immowelt parsers and reference resolvers, against
the raw answers in fixtures/ (see parsers.py's docstring for what each is)."""
import gzip
import json
import os

import pytest

from immowelt import parsers, refs

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def _json(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return json.load(f)


def _page(name):
    path = os.path.join(FIXTURES, name)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return f.read()
    with gzip.open(path + ".gz", "rt", encoding="utf-8") as f:
        return f.read()


CARD_KEYS = ["id", "legacy_id", "link", "title", "headline", "description", "listing_type", "property_type",
             "property_subtype", "is_project", "price", "prices", "rooms", "bedrooms", "living_area_sqm",
             "plot_area_sqm", "facts", "highlights", "energy_class", "condition", "features", "location", "image",
             "images", "is_new", "has_brokerage_fee", "has_floor_plan", "has_virtual_tour", "has_video", "seller",
             "seller_website", "created_at", "updated_at"]


# ---- cards -------------------------------------------------------------------------------------

def test_cards_of_a_rent_search():
    cards = _json("cards_berlin_rent.json")
    ids = _json("search_ids_berlin_rent.json")
    rows = parsers.parse_cards(cards, order=ids)
    assert [r["id"] for r in rows] == ids and len(rows) == 30
    first = rows[0]
    assert list(first) == CARD_KEYS
    assert first["id"] == "24PXKH7LC2IZ" and first["legacy_id"] == "8d477421-5deb-456d-9d9d-b78654b11f93"
    assert first["link"] == "https://www.immowelt.de/expose/8d477421-5deb-456d-9d9d-b78654b11f93"
    assert first["listing_type"] == "rent" and first["property_type"] == "apartment"
    assert first["price"] == {"amount": 525, "currency": "EUR", "text": "525 €", "kind": "cold_rent",
                              "per_sqm": None, "is_on_request": False}
    assert first["rooms"] == 2 and first["living_area_sqm"] == 64
    assert first["location"]["city"] == "Berlin" and first["location"]["country"] == "DE"
    assert first["location"]["is_address_published"] is False and "latitude" not in first["location"]
    assert "AD08DE8634" in first["location"]["place_ids"]
    assert first["seller"]["name"] == "Tauschwohnung GmbH" and first["seller"]["is_private"] is False
    assert first["seller"]["agency_id"] == "e80f3f66401d405195e806327c72484e"
    assert len(first["seller"]["phones"]) == 2
    assert first["seller_website"].startswith("https://www.tauschwohnung.com/")
    assert first["created_at"] == "2025-08-24T05:06:51Z" and first["updated_at"] == "2026-12-02T08:38:43Z"
    for row in rows:
        assert list(row) == CARD_KEYS
        assert row["price"]["amount"] is None or isinstance(row["price"]["amount"], (int, float))


def test_cards_keep_the_order_asked_and_drop_unknown_ids():
    cards = _json("cards_berlin_rent.json")[:3]
    order = [cards[2]["id"], "26ZZZZZZZZZZ", cards[0]["metadata"]["legacyId"]]
    rows = parsers.parse_cards(cards, order=order)
    assert [r["id"] for r in rows] == [cards[2]["id"], cards[0]["id"]]
    # one listing asked for by its Online-ID and by its uuid is one row
    twice = [cards[0]["id"], cards[0]["metadata"]["legacyId"], cards[1]["id"]]
    assert [r["id"] for r in parsers.parse_cards(cards, order=twice)] == [cards[0]["id"], cards[1]["id"]]


def test_a_card_of_every_kind():
    rows = {(r["property_type"], r["listing_type"], r["seller"]["type"]): r
            for r in parsers.parse_cards(_json("cards_kinds.json"))}
    assert len(rows) >= 14
    for row in rows.values():
        assert list(row) == CARD_KEYS and row["id"] and row["link"]
    private = rows[("apartment", "rent", "private")]
    assert private["seller"]["is_private"] is True and private["seller"]["link"] is None
    assert private["seller"]["agency_id"] is None and private["seller"]["imprint_link"] is None
    assert private["seller"]["phones"] == [] and private["seller_website"] is None
    assert private["legacy_id"] is None                       # a private listing has the short id only
    plot = rows[("plot", "buy", "agency")]
    assert plot["plot_area_sqm"] == 2559 and plot["living_area_sqm"] is None and plot["rooms"] is None
    assert plot["price"]["amount"] == 225000 and plot["price"]["per_sqm"] is not None
    project = rows[("project", "buy", "agency")]
    assert project["is_project"] is True and "/projekte/expose/" in project["link"]
    auction = rows[("house", "compulsory_auction", "agency")]
    assert auction["price"]["amount"] == 317500
    office = rows[("office", "rent", "agency")]               # quoted per m² alone
    assert office["price"] == {"amount": None, "currency": "EUR", "text": "12 €/m²", "kind": None, "per_sqm": 12,
                               "is_on_request": False}
    parking = rows[("parking", "rent", "agency")]
    assert parking["price"]["is_on_request"] is True and parking["price"]["amount"] is None
    assert parking["price"]["text"] == "Mietkosten auf Anfrage"


# ---- listing pages -------------------------------------------------------------------------------

def test_listing_with_every_section():
    r = parsers.parse_listing(_page("listing_rent_apartment.html"))
    assert r["id"] == "26WGF8GLS8BY" and r["legacy_id"] == "f1dbae65-5231-49b9-a99b-8f33323e6a3c"
    assert r["link"] == "https://www.immowelt.de/expose/f1dbae65-5231-49b9-a99b-8f33323e6a3c"
    assert r["reference_number"] == "Cosmo17.1"
    assert r["listing_type"] == "rent" and r["listing_subtype"] == "classic" and r["property_type"] == "apartment"
    assert r["price"] == {"amount": 2290, "currency": "EUR", "text": "2.290 €", "kind": "cold_rent",
                          "per_sqm": 21.99, "is_on_request": False}
    assert [(p["kind"], p["amount"]) for p in r["prices"]] == [("cold_rent", 2290), (None, 131), ("warm_rent", 2700)]
    assert r["price_notes"] == [{"name": "Kaution", "text": "3 Nettokaltmieten"}]
    assert r["rooms"] == 4 and r["living_area_sqm"] == 104.2
    assert r["year_built"] == 2025 and r["condition"] == "first_time_use" and r["condition_text"] == "Erstbezug"
    assert r["energy_class"] == "B" and r["energy_certificates"][0]["values"][0]["value"] == "64 kWh/(m²·a)"
    assert "Einbauküche" in r["features"] and r["feature_groups"][0]["name"] == "Allgemeine Informationen"
    assert r["location"]["street"] == "Archenholdstraße 19" and r["location"]["is_address_published"] is True
    assert round(r["location"]["latitude"], 4) == 52.5078 and round(r["location"]["longitude"], 4) == 13.5042
    assert len(r["images"]) == 35 and r["images"][0]["category"] == "building_facade"
    assert len(r["floor_plans"]) == 1 and r["virtual_tours"][0]["provider"] == "matterport"
    assert r["documents"] == [{"name": "Energieausweis.pdf",
                               "link": "https://mms.immowelt.de/6/c/a/4/6ca42d9d-6951-4946-b058-95f8088cf2ee.pdf"}]
    assert r["seller"]["name"] == "STRATEGIS AG" and r["seller"]["phones"] == ["030 44353300"]
    assert r["seller"]["contact_name"] == "Stefan Prill"
    assert r["seller_website"] == "https://www.strategis.eu/"
    assert r["created_at"] == "2026-11-18T12:31:33Z"
    assert "<" not in r["description"] and "\n" in r["description"]


def test_listing_of_a_private_seller():
    r = parsers.parse_listing(_page("listing_private_rent.html"))
    assert r["id"] == "26NHQJSFER9X" and r["legacy_id"] is None
    assert r["seller"]["is_private"] is True and r["seller"]["type"] == "private"
    assert r["seller"]["name"] == "André" and r["seller"]["link"] is None and r["seller"]["phones"] == []
    assert r["seller_website"] is None
    assert r["created_at"] == "2026-11-24T21:02:10Z"            # written with 7 fraction digits
    # "Weitere Kosten" holds a price row in place of a text
    assert r["price_notes"] == [{"name": "Weitere Kosten", "text": "Miete pro Stellplatz: 80 €"},
                                {"name": "Kaution", "text": "3600"}]


def test_listing_without_a_published_address_has_no_point():
    r = parsers.parse_listing(_page("listing_plot_buy.html"))
    assert r["property_type"] == "plot" and r["listing_type"] == "buy"
    assert r["location"]["is_address_published"] is False and r["location"]["street"] is None
    assert r["location"]["latitude"] is None and r["location"]["longitude"] is None
    assert r["plot_area_sqm"] == 2559 and r["price"]["amount"] == 225000


def test_project_page_lists_its_units():
    r = parsers.parse_listing(_page("listing_project.html"))
    assert r["is_project"] is True and r["property_type"] == "project"
    assert r["price"]["is_on_request"] is False and r["price"]["text"] == "Von 532.300 € bis 760.000 €"
    assert r["project"]["project_name"] == "Packhof-Quartier" and len(r["project"]["units"]) >= 3
    unit = r["project"]["units"][0]
    assert unit["id"] == "24IE1IJXCY3Z" and unit["price"] == 532300 and unit["rooms"] == 4
    assert unit["link"] == "https://www.immowelt.de/expose/cde5fbbf-30dd-4d56-b647-f5583b08aaea"
    # the project's text writes its line breaks out as backslash + n
    assert "\\n" not in r["description"] and "gewachsen.\nNicht nur die Lage" in r["description"]


def test_foreclosure_listing():
    r = parsers.parse_listing(_page("listing_auction.html"))
    assert r["listing_type"] == "compulsory_auction"
    assert r["price"]["amount"] == 317500 and r["price"]["per_sqm"] == 2035.26
    assert r["commission"] == "provisionsfrei; prov.frei" and r["highlights"] == ["provisionsfrei"]


def test_pages_without_listing_data():
    gone = _page("listing_not_found.html")                     # HTTP 410: the site's own error page
    with pytest.raises(parsers.PageNotFound):
        parsers.parse_listing(gone)
    blocked = _page("refused_interstitial.html")
    assert parsers.page_state(blocked) is None
    with pytest.raises(parsers.NoPageData):
        parsers.parse_listing(blocked)
    assert "captcha-delivery.com" in _json("refused_captcha.json")["url"]


def test_a_website_that_is_the_portal_itself_is_no_website():
    # a developer's project row carried https://www.immowelt.de/ as its own website (2026-12-02)
    card = json.loads(json.dumps(_json("cards_berlin_rent.json")[0]))
    card["provider"]["website"] = "https://www.immowelt.de/"
    assert parsers.parse_card(card)["seller_website"] is None
    card["provider"]["website"] = "https://www.immonet.de/anbieter/1"
    assert parsers.parse_card(card)["seller_website"] is None
    card["provider"]["website"] = "https://www.strategis.eu/"
    assert parsers.parse_card(card)["seller_website"] == "https://www.strategis.eu/"


def test_an_address_with_no_real_host_is_no_website():
    # agencies' websites as the site gave them (2026-12-02): 3fach Immobilien OG, EV Salzburg GmbH
    for junk in ("http://www./", "http://x/", "https://localhost/", "http://192.168.0.1/"):
        assert parsers._website(junk) is None, junk
    assert parsers._website("www.makler-mueller.de") == "www.makler-mueller.de"
    assert parsers._website("https://www.engelvoelkers.com/de-de/berlin/projekte/") == \
        "https://www.engelvoelkers.com/de-de/berlin/projekte/"


def test_escaped_names_dash_names_and_unrated_agencies():
    # agency b1dc98e53ed249f48cfe79d4a7293f09: its legal name arrives HTML-escaped (2026-12-02)
    assert parsers._text("&quot;meine-Stadt-Immobilien.de&quot; aavy Asset Managment GmbH") == \
        '"meine-Stadt-Immobilien.de" aavy Asset Managment GmbH'
    assert parsers._text("Engel & Völkers") == "Engel & Völkers"
    assert parsers._text("Haus&paradies Immobilien") == "Haus&paradies Immobilien"
    # agency f45ec35d43dc4548b17512a363ce9c43 is named "-" on its profile
    assert parsers._name("-") is None and parsers._name(" – ") is None
    assert parsers._name("A-Z Immobilien") == "A-Z Immobilien"
    # 0 stars with 0 reviews: nobody has rated the agency yet
    assert parsers._rating(0) is None and parsers._rating(None) is None
    assert parsers._rating(4.4) == 4.4


def test_description_with_markup_becomes_plain_text():
    # listing 24PXKH7LC2IZ (2026-12-02): the seller's text arrives with <br> tags; its headline has an arrow
    assert parsers._long_text("Was unsere Wohnung bietet:<br>- 2 Zimmer<br>- Wohnküche<br><br>Was wir suchen") == \
        "Was unsere Wohnung bietet:\n- 2 Zimmer\n- Wohnküche\n\nWas wir suchen"
    assert parsers._long_text("2 Zimmer (hell, ruhig) <-> ab 3 Zimmer") == "2 Zimmer (hell, ruhig) <-> ab 3 Zimmer"
    assert parsers._long_text("") is None and parsers._long_text(None) is None


# ---- agencies ------------------------------------------------------------------------------------

def test_agency_with_team_hours_and_rating():
    r, customer_id = parsers.parse_agency(_page("agency_tretter.html"), "7b5b7d2dd7f0434091d0ffecb41ee0c7")
    assert customer_id == "60362"
    assert r["id"] == "7b5b7d2dd7f0434091d0ffecb41ee0c7"
    assert r["link"] == "https://www.immowelt.de/profil/7b5b7d2dd7f0434091d0ffecb41ee0c7"
    assert r["name"] == "Barbara Tretter Immobilien" and r["type"] == "agency"
    assert r["website"] == "http://www.immobilien-tretter.de/" and r["email"] == "info@immobilien-tretter.de"
    assert r["phone"] == "09181 5107263" and r["mobile"] == "0151 70235208"
    assert list(r)[list(r).index("website"):list(r).index("website") + 4] == ["website", "email", "phone", "mobile"]
    assert r["address"] == {"street": "Sonnenallee 6a", "postcode": "92369",
                            "city": "Sengenthal bei Neumarkt i.d.Opf.", "region": None, "country": "DE"}
    assert r["team"][0] == {"name": "Barbara Tretter", "salutation": "mrs",
                            "role": "Ihre Immobilienmaklerin für 92318 Neumarkt und dem gesamten Landkreis",
                            "email": "info@immobilien-tretter.de", "phone": "+49(9181) 5107263",
                            "mobile": "+49(151) 70235208",
                            "photo": "https://filestore.immowelt.de/ProfilBilder/150_448db7d928ce4490b89df39b0e5121d9.jpg"}
    assert r["opening_hours"][0] == {"day": "monday", "slots": [
        {"opens": "09:00", "closes": "13:00", "is_by_appointment": False},
        {"opens": "14:00", "closes": "19:00", "is_by_appointment": False}]}
    assert r["rating"] == 5 and r["review_count"] == 71
    assert {"name": "friendliness", "rating": 5} in r["rating_categories"]
    assert r["languages"] == ["de", "en"] and r["memberships"] == ["ivd"]
    assert r["legal"]["vat_number"] == "DE302057272" and r["legal"]["representative"] == "Barbara Tretter"


def test_agency_without_rating_and_hours():
    r, customer_id = parsers.parse_agency(_page("agency_strategis.html"), "9e54973f13ffde498cb2190efc8b9890")
    assert customer_id == "1107086" and r["name"] == "STRATEGIS AG"
    assert r["rating"] is None and r["review_count"] is None and r["rating_categories"] == []
    assert r["opening_hours"] == [] and r["mobile"] is None
    assert r["legal"]["registration_number"] == "HRB 703 78" and r["legal"]["remarks"] is None
    assert r["team"][0]["name"] == "Heike Pippow" and r["team"][0]["photo"] is None


def test_agency_page_that_does_not_exist():
    html = _page("agency_not_found.html")                      # HTTP 404
    with pytest.raises(parsers.PageNotFound):
        parsers.parse_agency(html, "0" * 32)
    with pytest.raises(parsers.NoPageData):
        parsers.parse_agency(_page("refused_interstitial.html"), "0" * 32)


def test_agency_whose_legal_block_and_text_are_another_country_s():
    # every country has its key, null where the agency has nothing there: {"de": {...}, "be": null, "fr": null}
    state = parsers.page_state(_page("agency_tretter.html"))
    profile = state["app_supply_profile"]["data"]["agencyData"]["profile"]
    blocks = profile["legalInformation"]["countrySpecific"]
    profile["legalInformation"]["countrySpecific"] = {"de": None, "be": None, "at": blocks["de"]}
    profile["description"]["text"] = {"de": None, "at": "Ihr Makler in Wien"}
    html = 'window["__UFRN_LIFECYCLE_SERVERREQUEST__"]=JSON.parse(%s);</script>' % json.dumps(json.dumps(state))
    r, _ = parsers.parse_agency(html, "7b5b7d2dd7f0434091d0ffecb41ee0c7")
    assert r["legal"]["vat_number"] == "DE302057272" and r["description"] == "Ihr Makler in Wien"


def test_agency_directory():
    rows, total = parsers.parse_agencies(_json("agencies_berlin.json"))
    assert total == 5732 and len(rows) == 30
    assert rows[0]["name"] == "ACUSIA" and rows[0]["id"] == "8a19fa96e9124a77b1a322e9604210a5"
    assert rows[0]["link"] == "https://www.immowelt.de/profil/8a19fa96e9124a77b1a322e9604210a5"
    assert rows[0]["address"]["city"] == "Berlin" and rows[0]["latitude"] == 52.43578263908142
    assert rows[0]["updated_at"] == "2026-06-10T13:24:45Z"
    assert parsers.parse_agencies(_json("agencies_past_end.json")) == ([], 5732)


def test_agency_listing_counts_and_ids():
    # the answer also counts sold and rented; both were 0 on every agency tried, and are not offered
    assert parsers.parse_agency_counts(_json("agency_counts.json")) == {"for_sale": 107, "for_rent": 84, "new_build": 5}
    ids = parsers.parse_agency_property_ids(_json("agency_property_ids.json")["properties"])
    assert len(ids) == 84 and ids[0] == "26IVALTUZDRD"


# ---- places, prices ------------------------------------------------------------------------------

def test_places():
    rows = parsers.parse_places(_json("places_muench.json"))
    assert rows[0]["id"] == "AD08DE6345" and rows[0]["name"] == "München" and rows[0]["type"] == "city"
    assert rows[0]["country"] == "DE" and "80331" in rows[0]["postcodes"]
    assert round(rows[0]["latitude"], 2) == 48.15
    assert parsers.parse_places(_json("places_none.json")) == []


def test_market_prices():
    r = parsers.parse_market(_json("market_munich.json"), "AD08DE6345")
    assert r["city"] == "München" and r["region"] == "Bayern" and r["price_date"] == "2026-11-01"
    flat = r["rent"]["apartment"]
    assert flat["price_per_sqm"] == 21.68 and flat["price_per_sqm_low"] == 9.64 and flat["price_per_sqm_high"] == 42.48
    assert flat["change_1_year_percent"] == 2.8 and flat["index"][0] == {"date": "2021-10-01", "city": 100, "region": 100}
    assert r["sale"]["house"]["price_per_sqm"] > 1000
    assert parsers.parse_market({"cityName": None}, "AD02DE1") is None


# ---- refs ----------------------------------------------------------------------------------------

def test_property_refs():
    assert refs.resolve_property("26wgf8gls8by") == "expose/26WGF8GLS8BY"
    assert refs.resolve_property("F1DBAE65-5231-49b9-a99b-8f33323e6a3c") == "expose/f1dbae65-5231-49b9-a99b-8f33323e6a3c"
    assert refs.resolve_property("https://www.immowelt.de/expose/26nhqjsfer9x?x=1") == "expose/26NHQJSFER9X"
    assert refs.resolve_property("www.immowelt.de/projekte/expose/26cbb5926cht/") == "projekte/expose/26CBB5926CHT"
    assert refs.property_link("projekte/expose/26CBB5926CHT") == "https://www.immowelt.de/projekte/expose/26cbb5926cht"
    for bad in ("", "x", "https://www.zillow.com/expose/26WGF8GLS8BY", "https://www.immowelt.de/suche/berlin"):
        with pytest.raises(ValueError):
            refs.resolve_property(bad)
    assert refs.resolve_property_ids("26WGF8GLS8BY, 26wgf8gls8by https://www.immowelt.de/expose/26nhqjsfer9x") == [
        "26WGF8GLS8BY", "26NHQJSFER9X"]


def test_agency_and_place_refs():
    assert refs.resolve_agency("https://www.immowelt.de/profil/9E54973f13ffde498cb2190efc8b9890#impressum") == \
        "9e54973f13ffde498cb2190efc8b9890"
    assert refs.resolve_agency("https://www.immowelt.at/profil/9e54973f13ffde498cb2190efc8b9890") == \
        "9e54973f13ffde498cb2190efc8b9890"
    with pytest.raises(ValueError):
        refs.resolve_agency("60362")
    assert refs.agency_id_of_link("undefined") is None
    assert refs.is_place_id("ad08de8634") and refs.is_place_id("NBH2DE91302099") and refs.is_place_id("AD08AT2093")
    assert not refs.is_place_id("Berlin") and not refs.is_place_id("10115")
    assert refs.place_country("AD08AT2093") == "at"


def test_search_link():
    got = refs.resolve_search_link(
        "https://www.immowelt.de/classified-search?distributionTypes=Buy,Buy_Auction,Compulsory_Auction"
        "&estateTypes=House&locations=AD08DE6345&order=DateDesc&page=2&priceMax=500000&numberOfRoomsMin=3")
    assert got == {"criteria": {"distributionTypes": ["Buy", "Buy_Auction", "Compulsory_Auction"],
                                "estateTypes": ["House"], "priceMax": 500000, "numberOfRoomsMin": 3,
                                "location": {"placeIds": ["AD08DE6345"]}},
                   "order": "DateDesc", "page": 2}
    for bad in ("https://www.immowelt.de/expose/26WGF8GLS8BY",
                "https://www.immowelt.de/classified-search?estateTypes=House&locations=AD08DE6345",
                "https://www.immowelt.de/classified-search?distributionTypes=Buy&estateTypes=Castle&locations=AD08DE6345",
                "https://www.immowelt.de/classified-search?distributionTypes=Buy&estateTypes=House&locations=AD08DE6345&order=Bogus",
                # the search serves 333 pages; a later one answers HTTP 500
                "https://www.immowelt.de/classified-search?distributionTypes=Buy&estateTypes=House&locations=AD08DE6345&page=334"):
        with pytest.raises(ValueError):
            refs.resolve_search_link(bad)
    assert refs.resolve_search_link("https://www.immowelt.de/classified-search?distributionTypes=Buy&estateTypes=House"
                                    "&locations=AD08DE6345&page=333")["page"] == 333


def test_radius_polyline_matches_the_one_the_site_accepted():
    # the 3 km circle around 52.52, 13.405 that the count call answered for (research, 2026-11-28)
    assert refs.circle_polyline(52.52, 13.405, 3) == r"""mav_IgdypAfB`u@pH|r@pNzn@~S|h@nXla@b\pXr^tNz_@hDz_@kDp^wNb\sXnXma@|S}h@pNyn@pH{r@fB_u@gB_u@qH{r@qNyn@}S}h@oXma@c\sXq^wN{_@kD{_@hDs^tNc\pXoXla@_T|h@qNzn@qH|r@gB`u@"""


def test_every_filter_token_is_one_the_search_service_knows():
    schema = _json("search_criteria_schema.json")["properties"]

    def known(name):
        return set(__import__("re").findall(r'"([^"]+)"', schema[name]["effect_expects_item"]))

    # what is offered, plus what matched no listing (refs.NO_LISTINGS), is exactly the site's own list
    assert set(refs.FEATURES.values()) | refs.NO_LISTINGS["featuresIncluded"] <= known("featuresIncluded")
    assert set(refs.CONDITIONS.values()) | refs.NO_LISTINGS["buildState"] <= known("buildState")
    assert set(refs.SUBTYPES.values()) | refs.NO_LISTINGS["estateSubTypes"] == known("estateSubTypes")
    assert set(refs.HEATING.values()) | refs.NO_LISTINGS["energyTypes"] == known("energyTypes")
    assert set(refs.PROJECT_TYPES.values()) == known("projectTypes")
    assert set(refs.FURNISHED.values()) <= known("furnished")
    assert set(refs.FLOORS.values()) == known("locationsInBuildingIncluded")
    for key, tokens in refs.NO_LISTINGS.items():
        offered = {"estateTypes": refs.PROPERTY_TYPES, "featuresIncluded": refs.FEATURES, "energyTypes": refs.HEATING,
                   "buildState": refs.CONDITIONS, "estateSubTypes": refs.SUBTYPES}[key]
        assert not tokens & set(offered.values()), key


def test_a_search_link_still_reads_a_value_that_is_not_offered():
    got = refs.resolve_search_link("https://www.immowelt.de/classified-search?distributionTypes=Buy&estateTypes=House"
                                   "&estateSubTypes=Mansion&locations=AD08DE6345")
    assert got["criteria"]["estateSubTypes"] == ["Mansion"]
