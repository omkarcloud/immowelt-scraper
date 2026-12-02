"""Offline tests for the endpoint functions that decide without the site:
the place a search covers, and the price figures' country rule."""
import json
import os

import pytest

from scraper_errors import NotFound

from immowelt import api, refs

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def test_no_location_searches_the_whole_country():
    where, about = api._where(None, "de", None, None, None)
    assert where == {"placeIds": [refs.GERMANY]} and about["type"] == "country"
    where, about = api._where(None, "at", None, None, None)
    assert where == {"placeIds": [refs.AUSTRIA]} and about["id"] == "AD02AT1"


def test_a_country_typed_as_a_place_is_the_whole_country(monkeypatch):
    # the site's lookup has no place "Austria" (2026-12-02: 404 for location=Austria, country de and at)
    monkeypatch.setattr(api, "_places", lambda query, country: [])
    assert api._place("Austria", "de") == {"id": refs.AUSTRIA, "name": "Österreich", "type": "country"}
    assert api._place(" österreich ", "at")["id"] == refs.AUSTRIA
    assert api._place("Germany", "at")["id"] == refs.GERMANY
    where, about = api._where("Deutschland", "de", None, None, None)
    assert where == {"placeIds": [refs.GERMANY]} and about["type"] == "country"
    with pytest.raises(NotFound):
        api._place("Atlantis", "de")


def test_a_place_id_is_taken_as_it_is_and_a_point_becomes_a_circle():
    where, about = api._where("ad08de8634", "de", None, None, None)
    assert where == {"placeIds": ["AD08DE8634"]} and about["id"] == "AD08DE8634"
    where, about = api._where(None, "de", 52.52, 13.405, 3)
    assert list(where) == ["polylines"] and about["type"] == "radius" and about["radius_km"] == 3


def test_price_figures_are_german_only(monkeypatch):
    def never(place):
        raise AssertionError("an Austrian place is answered without asking the site")

    monkeypatch.setattr(api.fetch, "fetch_market", never)
    with pytest.raises(NotFound) as e:
        api._market("AD08AT2093")
    assert "German places only" in str(e.value)
    with open(os.path.join(FIXTURES, "market_munich.json"), encoding="utf-8") as f:
        munich = json.load(f)
    monkeypatch.setattr(api.fetch, "fetch_market", lambda place: munich)
    record = api._market("AD08DE6345")
    assert record["city"] == "München" and record["place_id"] == "AD08DE6345"
