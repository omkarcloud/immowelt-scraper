"""Reference resolvers and the token tables of /immowelt/*.

Ids immowelt uses (research 2026-11-28 / 2026-12-02):

    listing   the "Online-ID", 12 letters and digits (26WGF8GLS8BY), or the
              older uuid (f1dbae65-5231-49b9-a99b-8f33323e6a3c). Both open
              /expose/<id>; the card call takes both too. A private
              seller's listing has the short id only.
    project   a new-build project lives at /projekte/expose/<id>
    agency    the 32-hex profile hash of /profil/<hash>
    place     the site's own place id: AD08DE8634 (a city), AD04DE11 (a
              state), AD09DE475 (a district), NBH2DE91302099 (a
              neighbourhood), AD02DE1 (Germany), AD08AT2093 (Vienna)

The filter tokens are the ones the site's own search sends; the enums were
read from the search service's validation answers
(fixtures/search_criteria_schema.json).
"""
import math
import re
from urllib.parse import parse_qs, urlsplit

SITE = "https://www.immowelt.de"
GERMANY = "AD02DE1"
AUSTRIA = "AD02AT1"
# A country typed as a place: the site's lookup knows no place called "Austria" or "Deutschland"
# (2026-12-02: 404 for location=Austria, with country de and at); its id stands for the whole country.
COUNTRY_PLACES = {"germany": (GERMANY, "Deutschland"), "deutschland": (GERMANY, "Deutschland"),
                  "austria": (AUSTRIA, "Österreich"), "österreich": (AUSTRIA, "Österreich"),
                  "oesterreich": (AUSTRIA, "Österreich")}

_HOSTS = ("immowelt.de", "immowelt.at")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_SHORT_ID = re.compile(r"^[A-Za-z0-9]{6,14}$")
_AGENCY = re.compile(r"^[0-9a-f]{32}$", re.I)
_PLACE = re.compile(r"^(?:AD\d{2}|NBH\d|STRT|POCO)(?:DE|AT)\d+$", re.I)


def _site_path(value):
    """The path of an immowelt link, or None when `value` is not a link.
    Raises ValueError for another site's link."""
    if "://" not in value and not value.lower().startswith("www."):
        return None
    parts = urlsplit(value if "://" in value else "https://" + value)
    host = (parts.hostname or "").lower()
    if not any(host == h or host.endswith("." + h) for h in _HOSTS):
        raise ValueError("Not an immowelt link.")
    return parts.path.rstrip("/")


def is_uuid(value):
    """A listing's older uuid id (f1dbae65-5231-49b9-a99b-8f33323e6a3c), not its Online-ID."""
    return bool(_UUID.match(value or ""))


def _listing_id(value):
    if _UUID.match(value):
        return value.lower()
    if _SHORT_ID.match(value):
        return value.upper()
    raise ValueError("Not a listing id: use the Online-ID (26WGF8GLS8BY), the uuid of the listing link, "
                     "or the immowelt.de listing link.")


def resolve_property(value):
    """A listing id or link -> the page path ('expose/<id>' or
    'projekte/expose/<id>' for a new-build project link)."""
    value = (value or "").strip()
    path = _site_path(value)
    if path is None:
        return "expose/" + _listing_id(value)
    m = re.search(r"/(projekte/expose|expose)/([^/?#]+)$", path)
    if not m:
        raise ValueError("Not an immowelt listing link: it should look like https://www.immowelt.de/expose/<id>.")
    return f"{m.group(1)}/{_listing_id(m.group(2))}"


def property_id(path):
    """The id of a resolved property path."""
    return path.rsplit("/", 1)[-1]


def property_link(path):
    ident = property_id(path)
    return f"{SITE}/{path.rsplit('/', 1)[0]}/{ident if _UUID.match(ident) else ident.lower()}"


def resolve_property_ids(value):
    """'id, id, link' -> the list of listing ids (short id or uuid), in order, no doubles."""
    out = []
    for part in re.split(r"[,\s]+", (value or "").strip()):
        if not part:
            continue
        ident = property_id(resolve_property(part))
        if ident not in out:
            out.append(ident)
    if not out:
        raise ValueError("Give at least one listing id.")
    return out


def resolve_agency(value):
    """An agency's profile id or link -> the 32-hex profile id."""
    value = (value or "").strip()
    path = _site_path(value)
    if path is not None:
        m = re.search(r"/profil/([^/?#]+)$", path)
        if not m:
            raise ValueError("Not an immowelt agency link: it should look like https://www.immowelt.de/profil/<id>.")
        value = m.group(1)
    if not _AGENCY.match(value):
        raise ValueError("Not an agency id: use the 32-character id of the agency's link "
                         "(https://www.immowelt.de/profil/<id>), or the link itself.")
    return value.lower()


def agency_link(agency):
    return f"{SITE}/profil/{agency}"


def agency_id_of_link(link):
    """The profile id inside an agency link, or None (a private seller's is the text 'undefined')."""
    m = re.search(r"/profil/([0-9a-f]{32})", link or "", re.I)
    return m.group(1).lower() if m else None


def is_place_id(value):
    return bool(_PLACE.match((value or "").strip()))


def place_id(value):
    return value.strip().upper()


def place_country(place):
    """'de' or 'at', read from the place id (AD08AT2093 -> at)."""
    m = re.match(r"^(?:AD\d{2}|NBH\d|STRT|POCO)(DE|AT)", place or "", re.I)
    return m.group(1).lower() if m else None


# ---- search tokens ---------------------------------------------------------------------

# public value -> distributionTypes the search sends
LISTING_TYPES = {
    "rent": ["Rent"],
    "buy": ["Buy"],
    "auction": ["Buy_Auction"],
    "foreclosure": ["Compulsory_Auction"],
}
PROPERTY_TYPES = {
    "apartment": "Apartment", "house": "House", "plot": "Plot", "office": "Office", "parking": "Parking",
    "retail": "Trading", "hospitality": "Gastronomy_Hotel", "industrial": "Storage_Production",
    "agriculture": "Agriculture_Forestry", "senior_living": "Senior", "other": "Miscellaneous",
}
SORTS = {
    "relevance": "Default", "newest": "DateDesc", "price_low": "PriceAsc", "price_high": "PriceDesc",
    "price_per_sqm_low": "PricePerSquareMeterAsc", "price_per_sqm_high": "PricePerSquareMeterDesc",
    "rooms_low": "NumberOfRoomsAsc", "rooms_high": "NumberOfRoomsDesc",
    "area_low": "SpaceAsc", "area_high": "SpaceDesc",
}
RENT_PRICE_TYPES = {"cold": "Coldrent", "warm": "Warmrent"}
FEATURES = {
    "balcony": "Balcony_Terrace", "garden": "Garden", "elevator": "Elevator", "cellar": "Cellar",
    "fitted_kitchen": "Kitchen_Fully_Equipped", "parking": "Parking_Garage", "pets_allowed": "Pets_Allowed",
    "bathtub": "Bathtub", "bathroom_window": "Bathroom_Window", "air_conditioning": "Air_Condition",
    "swimming_pool": "Swimming_Pool", "step_free_access": "Reduce_Mobility_Access",
    "assisted_living": "Assisted_Living", "commission_free": "Commission_Free", "vacant": "Vacant",
}
ENERGY_CLASSES = {"a+": "A_PLUS", "a": "A", "b": "B", "c": "C", "d": "D", "e": "E", "f": "F", "g": "G", "h": "H"}
HEATING = {
    "central": "CENTRAL", "heat_pump": "HEAT_PUMP", "solar_heat": "SOLAR_HEAT", "solar_power": "SOLAR_POWER",
    "storey": "STOREY", "underfloor": "UNDERFLOOR",
}
FURNISHED = {"full": "Full", "part": "Part", "no": "No"}
CONDITIONS = {
    "first_time_use": "First_Time_Use", "first_time_use_after_refurbishment": "First_Time_Use_After_Refurbishment",
    "mint_condition": "Mint_Condition", "fully_renovated": "Fully_Renovated", "partly_renovated": "Partly_Renovated",
    "modernised": "Modernised", "refurbished": "Refurbished", "well_kept": "Well_Kept", "needs_renovation": "Need_Of_Renovation", "negotiable": "Negotiable",
    "projected": "Projected", "ripe_for_demolition": "Ripe_For_Demolition",
}
SELLER_TYPES = {"private": "Private", "professional": "Professional"}
FLOORS = {"ground_floor": "Groundfloor", "basement": "Half_Basement", "top_floor": "Roof_Storey"}
PROJECT_TYPES = {
    "existing": "Stock", "new_build": "New_Build", "projected": "Projected", "flat_share": "Flatsharing",
    "short_term": "Short_Time_Rental", "swap": "Swap_Apartment", "investment": "Investment",
    "life_annuity": "Life_Annuity", "resale": "Resale",
}
_SUBTYPE_TOKENS = (
    "Agriculture_Company Agriculture_Forestry Apart_Hotel Apartment_House Assisted_Living Atelier Bungalow "
    "Cafe_Bar_Pub Car_Park Carport Castle Chalet Club_Discotheque Commercial Commercial_Parc Coworking "
    "Double_Garage Duplex End_Terrace_House Farm_Ranch Farmhouse Finca Fishing Flatsharing_Room Forestry Garage "
    "Garage_Repair Garden_House Gardening Gite Hotel Hunting Industry Kiosk Lakeside_Property Leisure "
    "Leisure_Facility Living Living_And_Commercial Living_And_Commercial_Building Loft Logistics_Center "
    "Manor_House Medical Medical_Building Medical_Care Medical_Floor Mid_Terrace_House Misc_Agriculture "
    "Misc_Storage Mixed Mountain_Hut Multi_Family_House Multi_Storey Office_Building Office_Centre Office_Space "
    "Office_Storage_Building Open_Space Outdoor_Space Outside Parking_Area Penthouse Production_Hall "
    "Residential_Complex Restaurant Riding Rustico Sales_Area Semidetached_House Shared_Office Shopping_Centre "
    "Showroom_Space Single_Family_House Single_Office Special_Real_Estate Special_Use Store Street_Parking "
    "Studio Terrace Terrace_House Town_House Underground_Garage Underground_Parking_Space Unfinished_Attic_Space "
    "Villa Warehouse_Hall Winery").split()
SUBTYPES = {token.lower(): token for token in _SUBTYPE_TOKENS}

# The site's agency calls also take `sold` and `rented`: both were 0 on every one of 11 agencies
# (2026-12-02), so they are not offered.
AGENCY_LISTING_STATUSES = {"for_sale": "for_sale", "for_rent": "for_rent", "new_build": "new_build"}
# the keys of the agency's own counts answer, per status
AGENCY_COUNT_KEYS = {"for_sale": "forSale", "for_rent": "forRent", "new_build": "newBuild"}

# Values the site's search takes that matched no listing at all, in Germany, for sale or for rent,
# over every property type (/properties/count over every value, 2026-12-02): they are not offered
# as filter values, and a search link the site made that carries one is still read.
NO_LISTINGS = {
    "estateTypes": {"Building", "Project"},           # new-build projects: /projects/search
    "featuresIncluded": {"Exclusive"},
    "energyTypes": {"PHOTOVOLTAIC_PANELS", "THERMIC_PANELS"},
    "buildState": {"Restructured"},
    "estateSubTypes": set((
        "Barge Bed_N_Breakfast Boat_Dock Boutique Campsite Commercial_Villa Corner_Terrace_House Country_Cottage "
        "Fields Garage_Area Holiday_Park House_Park House_To_Build House_To_Build_With_Plot Kot Large_Town_House "
        "Loft_Atelier Mansion Meadow Mill Miscellaneous Mixed_Use_Building_Commercial Mobile_Home Orchard "
        "Pavilion Static_Caravan Structure").split()),
}

# The search answers HTTP 500 past these (research 2026-11-28): page x size <= 10,000.
PAGE_SIZE = 30
MAX_PAGE = 333
BATCH_MAX = 60          # 60 ids in one card call passed, 100 were refused at the edge
AGENCIES_PAGE_SIZE = 30
# The agency directory serves its first 10,000 agencies too: page 333 is its last, and past it the
# service answers HTTP 500, which read as an unknown place (2026-12-02, AD02DE1: 334 -> 500).
AGENCIES_MAX_PAGE = 333

# What a search link (/classified-search?…) may carry, and the criteria key of each.
_LINK_NUMBERS = ("priceMin", "priceMax", "numberOfRoomsMin", "numberOfRoomsMax", "numberOfBedroomsMin",
                 "numberOfBedroomsMax", "spaceMin", "spaceMax", "plotSpaceMin", "plotSpaceMax",
                 "yearOfConstructionMin", "yearOfConstructionMax")
_LINK_LISTS = ("distributionTypes", "estateTypes", "estateSubTypes", "projectTypes", "featuresIncluded",
               "energyCertificateClass", "energyTypes", "furnished", "buildState",
               "locationsInBuildingIncluded", "locationsInBuildingExcluded")
_LINK_TEXTS = ("classifiedBusiness", "priceType", "availableFromMax")


_LINK_TOKENS = {
    "distributionTypes": {v for values in LISTING_TYPES.values() for v in values},
    "estateTypes": set(PROPERTY_TYPES.values()), "estateSubTypes": set(SUBTYPES.values()),
    "projectTypes": set(PROJECT_TYPES.values()), "featuresIncluded": set(FEATURES.values()) | {"No_Media"},
    "energyCertificateClass": set(ENERGY_CLASSES.values()), "energyTypes": set(HEATING.values()),
    "furnished": set(FURNISHED.values()) | {"Not_Applicable"}, "buildState": set(CONDITIONS.values()) | {"No_Information"},
    "locationsInBuildingIncluded": set(FLOORS.values()), "locationsInBuildingExcluded": set(FLOORS.values()),
}
for _key, _tokens in NO_LISTINGS.items():
    _LINK_TOKENS[_key] = _LINK_TOKENS[_key] | _tokens


def resolve_search_link(value):
    """An immowelt search link (/classified-search?…) -> {"criteria", "order",
    "page"} as the site's own search call takes them."""
    value = (value or "").strip()
    path = _site_path(value)
    if path is None or not path.endswith("/classified-search"):
        raise ValueError("Not an immowelt search link: it should start with "
                         "https://www.immowelt.de/classified-search?")
    query = parse_qs(urlsplit(value if "://" in value else "https://" + value).query)

    def one(name):
        return (query.get(name) or [None])[0]

    def many(name):
        return [part for raw in query.get(name) or [] for part in raw.split(",") if part]

    criteria = {}
    for name in _LINK_LISTS:
        if many(name):
            criteria[name] = many(name)
    for name in _LINK_NUMBERS:
        if one(name):
            try:
                number = float(one(name))
            except ValueError:
                raise ValueError(f"The search link's {name} is not a number.")
            criteria[name] = int(number) if number.is_integer() else number
    for name in _LINK_TEXTS:
        if one(name):
            criteria[name] = one(name)
    for name, known in _LINK_TOKENS.items():
        unknown = [v for v in criteria.get(name) or [] if v not in known]
        if unknown:
            raise ValueError(f"The search link's {name} has a value immowelt's search does not take: {unknown[0]}.")
    if criteria.get("classifiedBusiness") and criteria["classifiedBusiness"] not in SELLER_TYPES.values():
        raise ValueError("The search link's classifiedBusiness is not Private or Professional.")
    if criteria.get("priceType") and criteria["priceType"] not in RENT_PRICE_TYPES.values():
        raise ValueError("The search link's priceType is not Coldrent or Warmrent.")
    places = [place_id(p) for p in many("locations")]
    if not places or not all(is_place_id(p) for p in places):
        raise ValueError("The search link names no place (its `locations` part).")
    criteria["location"] = {"placeIds": places}
    if not criteria.get("distributionTypes") or not criteria.get("estateTypes"):
        raise ValueError("The search link needs its distributionTypes and estateTypes parts.")
    order = one("order") or "Default"
    if order not in SORTS.values():
        raise ValueError(f"The search link's order {order!r} is not one immowelt has.")
    try:
        page = int(one("page") or 1)
    except ValueError:
        raise ValueError("The search link's page is not a number.")
    if page > MAX_PAGE:         # the search answers HTTP 500 past it, like the `page` param's own bound
        raise ValueError(f"The search link's page is past the last one immowelt serves ({MAX_PAGE}).")
    return {"criteria": criteria, "order": order, "page": max(page, 1)}


# ---- radius search -----------------------------------------------------------------------

def circle_polyline(lat, lng, radius_km, edges=32):
    """The circle the site's own radius control sends: a closed 32-edge
    polygon around the point as an encoded polyline (precision 5)."""
    earth = 6378137.0
    distance = radius_km * 1000.0 / earth
    lat1, lng1 = math.radians(lat), math.radians(lng)
    points = []
    for i in range(edges):
        bearing = 2 * math.pi * -i / edges
        lat2 = math.asin(math.sin(lat1) * math.cos(distance) + math.cos(lat1) * math.sin(distance) * math.cos(bearing))
        lng2 = lng1 + math.atan2(math.sin(bearing) * math.sin(distance) * math.cos(lat1),
                                 math.cos(distance) - math.sin(lat1) * math.sin(lat2))
        points.append((math.degrees(lat2), math.degrees(lng2)))
    points.append(points[0])
    return encode_polyline(points)


def encode_polyline(points, precision=5):
    out, last_lat, last_lng = [], 0, 0
    factor = 10 ** precision
    for lat, lng in points:
        ilat, ilng = int(round(lat * factor)), int(round(lng * factor))
        for delta in (ilat - last_lat, ilng - last_lng):
            delta = ~(delta << 1) if delta < 0 else delta << 1
            while delta >= 0x20:
                out.append(chr((0x20 | (delta & 0x1f)) + 63))
                delta >>= 5
            out.append(chr(delta + 63))
        last_lat, last_lng = ilat, ilng
    return "".join(out)
