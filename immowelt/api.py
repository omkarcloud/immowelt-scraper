"""The /immowelt/* endpoint functions (route_glue's route_table calls them
with the schema's loaded kwargs).

A search is three upstream calls: the ids of the page, their cards, and the
total (the count needs no cookie). The agency endpoints share ONE cached
page parse per agency: details returns it, listings takes the agency's
numeric customer id from it. A place given by name is resolved through the
site's own place lookup and cached for a week.
"""
import math

from cache import cached_call
from scraper_errors import NotFound, UpstreamError

from immowelt import cache_config as ttl
from immowelt import fetch, parsers, refs


# ---- places ----------------------------------------------------------------------------------

def _lookup(query, country):
    return parsers.parse_places(fetch.fetch_autocomplete(query, country))


def _places(query, country):
    return cached_call("immowelt.places", {"query": query.lower(), "country": country}, _lookup, ttl.PLACES_CACHE)


def locations_search(query, country="de"):
    results = _places(query, country)
    return {"query": query, "country": country.upper(), "count": len(results), "results": results}


def _place(location, country):
    """A place id or a place name -> {"id", "name", "type"} (the first match of the site's lookup)."""
    if refs.is_place_id(location):
        return {"id": refs.place_id(location), "name": None, "type": None}
    whole = refs.COUNTRY_PLACES.get(location.strip().lower())
    if whole:
        return {"id": whole[0], "name": whole[1], "type": "country"}
    matches = _places(location, country)
    if not matches:
        raise NotFound(f"No place on immowelt matches {location!r}. Find its id with /locations/search.")
    return {key: matches[0][key] for key in ("id", "name", "type")}


def _where(location, country, lat, lng, radius_km):
    """(the criteria's location, what the answer says about it). No location
    and no point: the whole country (Germany, or Austria with country=at)."""
    if lat is not None:
        polyline = refs.circle_polyline(lat, lng, radius_km)
        return {"polylines": [polyline]}, {"id": None, "name": None, "type": "radius", "latitude": lat,
                                           "longitude": lng, "radius_km": radius_km}
    whole = refs.AUSTRIA if country == "at" else refs.GERMANY
    place = _place(location, country) if location else {"id": whole, "name": None, "type": "country"}
    return {"placeIds": [place["id"]]}, {**place, "latitude": None, "longitude": None, "radius_km": None}


# ---- the search criteria -----------------------------------------------------------------------

_NUMBERS = {"min_price": "priceMin", "max_price": "priceMax", "min_rooms": "numberOfRoomsMin",
            "max_rooms": "numberOfRoomsMax", "min_bedrooms": "numberOfBedroomsMin",
            "max_bedrooms": "numberOfBedroomsMax", "min_living_area": "spaceMin", "max_living_area": "spaceMax",
            "min_plot_area": "plotSpaceMin", "max_plot_area": "plotSpaceMax",
            "min_year_built": "yearOfConstructionMin", "max_year_built": "yearOfConstructionMax"}
_LISTS = {"features": "featuresIncluded", "energy_class": "energyCertificateClass", "heating": "energyTypes",
          "furnished": "furnished", "condition": "buildState", "subtype": "estateSubTypes",
          "floor": "locationsInBuildingIncluded", "exclude_floor": "locationsInBuildingExcluded",
          "project_type": "projectTypes"}


def _whole(value):
    return int(value) if isinstance(value, float) and value.is_integer() else value


def _criteria(data, where):
    criteria = {
        "distributionTypes": refs.LISTING_TYPES[data.get("listing_type") or "rent"],
        "estateTypes": [refs.PROPERTY_TYPES[t] for t in data.get("property_type") or ["apartment"]],
        "location": where,
    }
    for name, key in _NUMBERS.items():
        if data.get(name) is not None:
            criteria[key] = _whole(data[name])
    for name, key in _LISTS.items():
        if data.get(name):
            criteria[key] = data[name]
    if data.get("seller_type"):
        criteria["classifiedBusiness"] = data["seller_type"]
    if data.get("rent_price_type"):
        criteria["priceType"] = data["rent_price_type"]
    if data.get("available_by"):
        criteria["availableFromMax"] = data["available_by"]
    return criteria


def _total(criteria, projects=False):
    """The search's total, or None when the count call failed: a search page is still an answer."""
    try:
        return fetch.fetch_count(criteria, projects=projects)
    except UpstreamError:
        return None


def _pagination(page, size, total, rows):
    if total is None:
        return {"page": page, "items_per_page": size, "total_pages": None, "total_count": None,
                "has_next": rows == size and page < refs.MAX_PAGE}
    # the site serves the first 10,000 rows of a search and no more
    return {"page": page, "items_per_page": size,
            "total_pages": min(math.ceil(total / size), refs.MAX_PAGE), "total_count": total}


def _rows(ids):
    return parsers.parse_cards(fetch.fetch_cards(ids), order=ids) if ids else []


# ---- properties ------------------------------------------------------------------------------

def _search(**data):
    if data.get("link"):
        link = data["link"]
        criteria, order = link["criteria"], data.get("sort") or link["order"]
        page = data["page"] if data["page"] > 1 else link["page"]
        about = {"id": criteria["location"]["placeIds"][0], "name": None, "type": None,
                 "latitude": None, "longitude": None, "radius_km": None}
    else:
        where, about = _where(data.get("location"), data.get("country"), data.get("lat"), data.get("lng"),
                              data.get("radius_km"))
        criteria, order, page = _criteria(data, where), data.get("sort") or "Default", data["page"]
    ids = fetch.fetch_search_ids(criteria, page, refs.PAGE_SIZE, order)
    rows = _rows(ids)
    return {"location": about,
            "pagination": _pagination(page, refs.PAGE_SIZE, _total(criteria), len(ids)),
            "results": rows}


def properties_search(**data):
    return cached_call("immowelt.search", data, _search, ttl.SEARCH_CACHE)


def _count(**data):
    where, about = _where(data.get("location"), data.get("country"), data.get("lat"), data.get("lng"),
                          data.get("radius_km"))
    return {"location": about, "total_count": fetch.fetch_count(_criteria(data, where))}


def properties_count(**data):
    return cached_call("immowelt.count", data, _count, ttl.COUNT_CACHE)


def _listing(id):
    html = fetch.fetch_listing_page(id)
    try:
        record = parsers.parse_listing(html)
    except parsers.PageNotFound:
        raise NotFound(f"Listing {refs.property_id(id)} not found on immowelt: it does not exist or is no longer online.")
    except parsers.NoPageData as e:
        raise fetch.ImmoweltUpstreamError(str(e))
    if not record.get("link"):
        record["link"] = refs.property_link(id)
    return record


def property_details(id):
    return cached_call("immowelt.listing", {"id": id}, _listing, ttl.LISTING_CACHE)


def _batch(ids):
    rows = _rows(ids)
    found = {str(key).lower() for row in rows for key in (row["id"], row["legacy_id"]) if key}
    return {"count": len(rows), "not_found_ids": [i for i in ids if i.lower() not in found], "results": rows}


def properties_batch(ids):
    return cached_call("immowelt.batch", {"ids": ids}, _batch, ttl.BATCH_CACHE)


# ---- projects --------------------------------------------------------------------------------

def _projects(**data):
    where, about = _where(data.get("location"), data.get("country"), data.get("lat"), data.get("lng"),
                          data.get("radius_km"))
    criteria = {"distributionTypes": ["Buy"],
                "estateTypes": [refs.PROPERTY_TYPES[t] for t in data.get("property_type") or ["apartment", "house"]],
                "projectTypes": ["New_Build"], "location": where}
    ids = fetch.fetch_search_ids(criteria, data["page"], refs.PAGE_SIZE, "Default", projects=True)
    count_criteria = {k: v for k, v in criteria.items() if k != "projectTypes"}
    return {"location": about,
            "pagination": _pagination(data["page"], refs.PAGE_SIZE, _total(count_criteria, projects=True), len(ids)),
            "results": _rows(ids)}


def projects_search(**data):
    return cached_call("immowelt.projects", data, _projects, ttl.SEARCH_CACHE)


# ---- agencies --------------------------------------------------------------------------------

def _agencies(**data):
    if data.get("lat") is not None:
        about = {"id": None, "name": None, "type": "radius", "latitude": data["lat"], "longitude": data["lng"],
                 "radius_km": data["radius_km"]}
        raw = fetch.fetch_agencies(lat=data["lat"], lng=data["lng"], radius_km=data["radius_km"], page=data["page"],
                                   size=refs.AGENCIES_PAGE_SIZE)
    else:
        place = _place(data["location"], data.get("country"))
        about = {**place, "latitude": None, "longitude": None, "radius_km": None}
        raw = fetch.fetch_agencies(place=place["id"], page=data["page"], size=refs.AGENCIES_PAGE_SIZE)
    rows, total = parsers.parse_agencies(raw)
    return {"location": about,
            "pagination": _pagination(data["page"], refs.AGENCIES_PAGE_SIZE, total, len(rows)) if total is not None
            else {"page": data["page"], "items_per_page": refs.AGENCIES_PAGE_SIZE, "total_pages": None,
                  "total_count": None, "has_next": len(rows) == refs.AGENCIES_PAGE_SIZE},
            "results": rows}


def agencies_search(**data):
    return cached_call("immowelt.agencies", data, _agencies, ttl.AGENCIES_CACHE)


def _agency_page(agency):
    html = fetch.fetch_agency_page(agency)
    try:
        record, customer_id = parsers.parse_agency(html, agency)
    except parsers.PageNotFound:
        raise NotFound(f"Agency {agency} not found on immowelt.")
    except parsers.NoPageData as e:
        raise fetch.ImmoweltUpstreamError(str(e))
    return {"record": record, "customer_id": customer_id}


def _agency(agency):
    return cached_call("immowelt.agency", {"agency": agency}, _agency_page, ttl.AGENCY_CACHE)


def _agency_counts(agency, customer_id):
    return parsers.parse_agency_counts(fetch.fetch_agency_counts(customer_id, agency))


def _counts(agency, customer_id):
    """The agency's listing counts per status; None when it has no customer id or the call failed."""
    if not customer_id:
        return None
    try:
        return cached_call("immowelt.agency_counts", {"agency": agency, "customer_id": customer_id},
                           _agency_counts, ttl.AGENCY_LISTINGS_CACHE)
    except UpstreamError:
        return None


def agency_details(agency):
    page = _agency(agency)
    record = dict(page["record"])
    record["listing_counts"] = _counts(agency, page["customer_id"])
    return record


def _agency_ids(agency, customer_id, status):
    return parsers.parse_agency_property_ids(fetch.fetch_agency_property_ids(customer_id, agency, status))


def _agency_listings(agency, status, page):
    found = _agency(agency)
    record, customer_id = found["record"], found["customer_id"]
    ids = cached_call("immowelt.agency_ids", {"agency": agency, "customer_id": customer_id, "status": status},
                      _agency_ids, ttl.AGENCY_LISTINGS_CACHE) if customer_id else []
    start = (page - 1) * refs.PAGE_SIZE
    return {"agency": {"id": record["id"], "name": record["name"], "link": record["link"]},
            "status": status,
            "listing_counts": _counts(agency, customer_id),
            "pagination": _pagination(page, refs.PAGE_SIZE, len(ids), 0),
            "results": _rows(ids[start:start + refs.PAGE_SIZE])}


def agency_listings(**data):
    return cached_call("immowelt.agency_listings", data, _agency_listings, ttl.AGENCY_LISTINGS_CACHE)


# ---- prices ----------------------------------------------------------------------------------

def _market(location):
    place = _place(location, "de")
    if refs.place_country(place["id"]) == "at":
        raise NotFound(f"immowelt publishes price figures for German places only, not for {location!r}.")
    record = parsers.parse_market(fetch.fetch_market(place["id"]), place["id"])
    if record is None:
        raise NotFound(f"immowelt publishes no price figures for {location!r}.")
    return record


def market_prices(**data):
    return cached_call("immowelt.market", data, _market, ttl.MARKET_CACHE)
