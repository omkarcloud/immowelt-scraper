"""Offline tests for the /immowelt/* request schemas: accepted forms,
rejected forms, the error message."""
import pytest

from schema_fields import load_query

from immowelt import refs, schemas


def ok(schema, query):
    data, error = load_query(schema, query)
    assert error is None, error
    return data


def bad(schema, query, field):
    data, error = load_query(schema, query)
    assert data is None and field in error["errors"], error
    return error["errors"][field][0]


def test_search_defaults():
    data = ok(schemas.PropertiesSearchSchema, {})
    assert data["page"] == 1 and data["country"] == "de"
    assert data["location"] is None and data["listing_type"] is None and data["property_type"] is None
    assert data["sort"] is None and data["link"] is None


def test_search_filters_map_to_the_site_tokens():
    data = ok(schemas.PropertiesSearchSchema, {
        "location": " Berlin ", "listing_type": "BUY", "property_type": "house, apartment", "min_price": "100000",
        "max_price": "500000", "min_rooms": "2.5", "features": "balcony,Garden", "energy_class": "a+,B",
        "heating": "heat_pump", "furnished": "full", "condition": "first_time_use,needs_renovation",
        "seller_type": "private", "subtype": "penthouse,loft", "floor": "ground_floor", "exclude_floor": "top_floor",
        "project_type": "new_build", "available_by": "2027-01-01", "sort": "price_low", "page": "3"})
    assert data["location"] == "Berlin" and data["listing_type"] == "buy"
    assert data["property_type"] == ["house", "apartment"]
    assert data["min_price"] == 100000 and data["min_rooms"] == 2.5
    assert data["features"] == ["Balcony_Terrace", "Garden"] and data["energy_class"] == ["A_PLUS", "B"]
    assert data["heating"] == ["HEAT_PUMP"] and data["furnished"] == ["Full"]
    assert data["condition"] == ["First_Time_Use", "Need_Of_Renovation"] and data["seller_type"] == "Private"
    assert data["subtype"] == ["Penthouse", "Loft"] and data["floor"] == ["Groundfloor"]
    assert data["exclude_floor"] == ["Roof_Storey"] and data["project_type"] == ["New_Build"]
    assert data["available_by"] == "2027-01-01" and data["sort"] == "PriceAsc" and data["page"] == 3


@pytest.mark.parametrize("sort,token", list(refs.SORTS.items()))
def test_every_sort(sort, token):
    assert ok(schemas.PropertiesSearchSchema, {"sort": sort})["sort"] == token


def test_search_rejects_what_the_site_does_not_have():
    assert "Must be one of" in bad(schemas.PropertiesSearchSchema, {"sort": "cheapest"}, "sort")
    assert "not one of" in bad(schemas.PropertiesSearchSchema, {"property_type": "castle"}, "property_type")
    for name, value in (("property_type", "building"), ("property_type", "project"), ("features", "exclusive"),
                        ("heating", "photovoltaic"), ("condition", "restructured"), ("subtype", "mansion")):
        assert "not one of" in bad(schemas.PropertiesSearchSchema, {name: value}, name)    # matched no listing
    assert "not one of" in bad(schemas.PropertiesSearchSchema, {"features": "balcony,sauna"}, "features")
    assert "not one of" in bad(schemas.PropertiesSearchSchema, {"energy_class": "Z"}, "energy_class")
    assert "Must be one of" in bad(schemas.PropertiesSearchSchema, {"listing_type": "lease"}, "listing_type")
    assert "Must be one of" in bad(schemas.PropertiesSearchSchema, {"country": "ch"}, "country")
    bad(schemas.PropertiesSearchSchema, {"page": "334"}, "page")          # the site serves 10,000 rows of a search
    bad(schemas.PropertiesSearchSchema, {"page": "0"}, "page")
    bad(schemas.PropertiesSearchSchema, {"min_price": "-1"}, "min_price")
    bad(schemas.PropertiesSearchSchema, {"available_by": "01.01.2027"}, "available_by")
    bad(schemas.PropertiesSearchSchema, {"colour": "red"}, "colour")       # an unknown param


def test_search_bounds_and_rent_price_type():
    assert "above" in bad(schemas.PropertiesSearchSchema, {"min_price": "900", "max_price": "500"}, "min_price")
    assert "above" in bad(schemas.PropertiesSearchSchema, {"min_rooms": "5", "max_rooms": "2"}, "min_rooms")
    assert ok(schemas.PropertiesSearchSchema, {"max_price": "800", "rent_price_type": "warm"})["rent_price_type"] == "Warmrent"
    assert "listing_type=rent" in bad(schemas.PropertiesSearchSchema,
                                      {"listing_type": "buy", "max_price": "800", "rent_price_type": "warm"}, "rent_price_type")
    assert "needs" in bad(schemas.PropertiesSearchSchema, {"rent_price_type": "cold"}, "rent_price_type")


def test_radius_search():
    data = ok(schemas.PropertiesSearchSchema, {"lat": "52.52", "lng": "13.405", "radius_km": "3"})
    assert (data["lat"], data["lng"], data["radius_km"]) == (52.52, 13.405, 3)
    assert "together" in bad(schemas.PropertiesSearchSchema, {"lat": "52.52"}, "radius_km")
    assert "not both" in bad(schemas.PropertiesSearchSchema,
                             {"location": "Berlin", "lat": "52.52", "lng": "13.4", "radius_km": "3"}, "location")
    assert "between" in bad(schemas.PropertiesSearchSchema, {"lat": "52.52", "lng": "13.4", "radius_km": "500"}, "radius_km")
    assert "point" in bad(schemas.PropertiesSearchSchema, {"lat": "152", "lng": "13.4", "radius_km": "3"}, "lat")


def test_search_link():
    link = ("https://www.immowelt.de/classified-search?distributionTypes=Rent&estateTypes=Apartment"
            "&locations=AD08DE8634&order=DateDesc&page=2")
    data = ok(schemas.PropertiesSearchSchema, {"link": link})
    assert data["link"] == {"criteria": {"distributionTypes": ["Rent"], "estateTypes": ["Apartment"],
                                         "location": {"placeIds": ["AD08DE8634"]}}, "order": "DateDesc", "page": 2}
    assert "leave out location" in bad(schemas.PropertiesSearchSchema, {"link": link, "location": "Berlin"}, "link")
    assert "leave out listing_type" in bad(schemas.PropertiesSearchSchema, {"link": link, "listing_type": "rent"}, "link")
    assert "search link" in bad(schemas.PropertiesSearchSchema, {"link": "https://www.immowelt.de/expose/26WGF8GLS8BY"}, "link")
    assert "immowelt link" in bad(schemas.PropertiesSearchSchema, {"link": "https://www.immobilienscout24.de/Suche"}, "link")


def test_property_id_or_link():
    assert ok(schemas.PropertySchema, {"id": "26wgf8gls8by"}) == {"id": "expose/26WGF8GLS8BY"}
    assert ok(schemas.PropertySchema, {"id": "https://www.immowelt.de/expose/f1dbae65-5231-49b9-a99b-8f33323e6a3c"}) == {
        "id": "expose/f1dbae65-5231-49b9-a99b-8f33323e6a3c"}
    assert ok(schemas.PropertySchema, {"id": "https://www.immowelt.de/projekte/expose/26cbb5926cht"}) == {
        "id": "projekte/expose/26CBB5926CHT"}
    assert "Not a listing id" in bad(schemas.PropertySchema, {"id": "a b"}, "id")
    assert "Not an immowelt link" in bad(schemas.PropertySchema, {"id": "https://example.com/expose/1"}, "id")
    bad(schemas.PropertySchema, {}, "id")


def test_batch_ids():
    data = ok(schemas.PropertiesBatchSchema, {"ids": "26WGF8GLS8BY, https://www.immowelt.de/expose/26nhqjsfer9x"})
    assert data == {"ids": ["26WGF8GLS8BY", "26NHQJSFER9X"]}
    many = ",".join("26AAAAAAA%03d" % n for n in range(61))
    assert "At most 60" in bad(schemas.PropertiesBatchSchema, {"ids": many}, "ids")
    bad(schemas.PropertiesBatchSchema, {"ids": "26WGF8GLS8BY,!!"}, "ids")
    bad(schemas.PropertiesBatchSchema, {}, "ids")


def test_count_takes_the_search_filters_and_no_paging():
    assert ok(schemas.PropertiesCountSchema, {"location": "AD08DE8634", "max_price": "800"})["max_price"] == 800
    bad(schemas.PropertiesCountSchema, {"page": "2"}, "page")
    bad(schemas.PropertiesCountSchema, {"sort": "newest"}, "sort")


def test_locations_search():
    assert ok(schemas.LocationsSearchSchema, {"query": "  Münch "}) == {"query": "Münch", "country": "de"}
    assert ok(schemas.LocationsSearchSchema, {"query": "wien", "country": "AT"})["country"] == "at"
    bad(schemas.LocationsSearchSchema, {}, "query")


def test_agencies():
    assert ok(schemas.AgenciesSearchSchema, {"location": "Berlin"})["page"] == 1
    assert ok(schemas.AgenciesSearchSchema, {"lat": "48.137", "lng": "11.575", "radius_km": "5"})["radius_km"] == 5
    assert "Give a location" in bad(schemas.AgenciesSearchSchema, {}, "location")
    # the directory serves 10,000 agencies: page 334 answered HTTP 500 for all of Germany (2026-12-02)
    assert ok(schemas.AgenciesSearchSchema, {"location": "AD02DE1", "page": "333"})["page"] == 333
    bad(schemas.AgenciesSearchSchema, {"location": "AD02DE1", "page": "334"}, "page")
    agency = "9e54973f13ffde498cb2190efc8b9890"
    assert ok(schemas.AgencySchema, {"agency": agency.upper()}) == {"agency": agency}
    assert ok(schemas.AgencySchema, {"agency": f"https://www.immowelt.de/profil/{agency}"}) == {"agency": agency}
    assert "Not an agency id" in bad(schemas.AgencySchema, {"agency": "strategis"}, "agency")
    data = ok(schemas.AgencyListingsSchema, {"agency": agency})
    assert data["status"] == "for_sale" and data["page"] == 1
    assert ok(schemas.AgencyListingsSchema, {"agency": agency, "status": "For_Rent"})["status"] == "for_rent"
    assert "Must be one of" in bad(schemas.AgencyListingsSchema, {"agency": agency, "status": "leased"}, "status")
    for status in ("sold", "rented"):                                   # 0 on every agency tried: not offered
        bad(schemas.AgencyListingsSchema, {"agency": agency, "status": status}, "status")


def test_projects_and_market():
    assert ok(schemas.ProjectsSearchSchema, {"location": "Berlin", "property_type": "house"})["property_type"] == ["house"]
    assert "not one of" in bad(schemas.ProjectsSearchSchema, {"property_type": "plot"}, "property_type")
    assert ok(schemas.MarketPricesSchema, {"location": "AD08DE6345"}) == {"location": "AD08DE6345"}
    bad(schemas.MarketPricesSchema, {}, "location")
    bad(schemas.MarketPricesSchema, {"location": "Wien", "country": "at"}, "country")    # Germany only


def test_every_field_says_what_it_takes():
    for name in dir(schemas):
        schema = getattr(schemas, name)
        if isinstance(schema, type) and issubclass(schema, schemas.BaseSchema) and name.endswith("Schema") \
                and schema is not schemas.BaseSchema:
            for field_name, field in schema().fields.items():
                assert field.metadata.get("description"), f"{name}.{field_name}"
