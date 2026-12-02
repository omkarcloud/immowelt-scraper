"""Marshmallow request schemas for every /immowelt/* route.

ONE param per input, each taking an id OR the site's own link:

    id         a listing's Online-ID (26WGF8GLS8BY), its uuid, or its
               immowelt.de link (a new-build project's link too)
    ids        up to 60 of those, comma-separated
    agency     the 32-character id of an agency's link, or the link
    location   a place id (AD08DE8634, from /immowelt/locations/search) or
               a place name ("Berlin", "80331"), resolved to the first match
    link       a search link copied from immowelt.de (/classified-search?…);
               it carries its own place, filters, sort and page

The filter values are the site's own, in plain words (refs.py holds the
token each one sends). A value immowelt does not have is a 400 here: the
site's search answers an unknown one with HTTP 500.
"""
from marshmallow import ValidationError, fields, validates_schema

from schema_fields import (BaseSchema, ChoiceField, CommaListField, DateField, NonNegativeNumber, PageField,
                           PositiveInt, Price, QueryField, RefField, StrippedString)

from immowelt import refs

FILTER_FIELDS = ("min_price", "max_price", "rent_price_type", "min_rooms", "max_rooms", "min_bedrooms",
                 "max_bedrooms", "min_living_area", "max_living_area", "min_plot_area", "max_plot_area",
                 "min_year_built", "max_year_built", "features", "energy_class", "heating", "furnished",
                 "condition", "seller_type", "subtype", "floor", "exclude_floor", "project_type", "available_by")


class PropertyRefField(RefField):
    resolver = staticmethod(refs.resolve_property)


class PropertyIdsField(RefField):
    resolver = staticmethod(refs.resolve_property_ids)

    def _deserialize(self, value, attr, data, **kwargs):
        ids = super()._deserialize(value, attr, data, **kwargs)
        if ids and len(ids) > refs.BATCH_MAX:
            raise ValidationError(f"At most {refs.BATCH_MAX} ids in one call.")
        return ids


class AgencyRefField(RefField):
    resolver = staticmethod(refs.resolve_agency)


class SearchLinkField(RefField):
    resolver = staticmethod(refs.resolve_search_link)


def _list(mapping, what, max_items=10):
    return CommaListField(value_map=mapping, max_items=max_items, metadata={"description": what})


class _Place(BaseSchema):
    location = StrippedString(load_default=None, metadata={
        "description": "place id (AD08DE8634) or place name / postcode (Berlin, 80331); "
                       "default: the whole country"})
    country = ChoiceField(["de", "at"], load_default="de", metadata={
        "description": "de (default) or at: the country a place name is looked up in, and the one searched "
                       "when no location is given"})
    lat = fields.Float(load_default=None, metadata={"description": "latitude of the centre of a radius search"})
    lng = fields.Float(load_default=None, metadata={"description": "longitude of the centre of a radius search"})
    radius_km = NonNegativeNumber(load_default=None, metadata={
        "description": "radius around lat / lng in kilometres (0.5 to 100)"})

    @validates_schema
    def _point_is_whole(self, data, **kwargs):
        point = [data.get(k) is not None for k in ("lat", "lng", "radius_km")]
        if any(point) and not all(point):
            raise ValidationError("A radius search needs lat, lng and radius_km together.", "radius_km")
        if all(point):
            if data.get("location"):
                raise ValidationError("Give a location or a lat / lng / radius_km, not both.", "location")
            if not (-90 <= data["lat"] <= 90 and -180 <= data["lng"] <= 180):
                raise ValidationError("lat / lng are not a point on the map.", "lat")
            if not 0.5 <= data["radius_km"] <= 100:
                raise ValidationError("Must be between 0.5 and 100.", "radius_km")


class _Filters(_Place):
    listing_type = ChoiceField(list(refs.LISTING_TYPES), metadata={
        "description": "rent (default), buy, auction or foreclosure"})
    property_type = CommaListField(allowed=list(refs.PROPERTY_TYPES), upper=False, max_items=13, metadata={
        "description": "one or more of: " + ", ".join(refs.PROPERTY_TYPES) + "; default apartment"})
    min_price = Price(metadata={"description": "lowest price in euros (the rent, or the purchase price)"})
    max_price = Price(metadata={"description": "highest price in euros"})
    rent_price_type = ChoiceField(refs.RENT_PRICE_TYPES, metadata={
        "description": "which rent the price bounds mean: cold (default, without utilities) or warm"})
    min_rooms = NonNegativeNumber(metadata={"description": "fewest rooms"})
    max_rooms = NonNegativeNumber(metadata={"description": "most rooms"})
    min_bedrooms = NonNegativeNumber(metadata={"description": "fewest bedrooms"})
    max_bedrooms = NonNegativeNumber(metadata={"description": "most bedrooms"})
    min_living_area = NonNegativeNumber(metadata={"description": "smallest living area in m²"})
    max_living_area = NonNegativeNumber(metadata={"description": "largest living area in m²"})
    min_plot_area = NonNegativeNumber(metadata={"description": "smallest plot in m²"})
    max_plot_area = NonNegativeNumber(metadata={"description": "largest plot in m²"})
    min_year_built = PositiveInt(max_value=2100, metadata={"description": "built in this year or later"})
    max_year_built = PositiveInt(max_value=2100, metadata={"description": "built in this year or earlier"})
    features = _list(refs.FEATURES, "must have all of: " + ", ".join(refs.FEATURES), 16)
    energy_class = _list(refs.ENERGY_CLASSES, "energy efficiency class, one or more of: A+, A, B, C, D, E, F, G, H")
    heating = _list(refs.HEATING, "heating, one or more of: " + ", ".join(refs.HEATING))
    furnished = _list(refs.FURNISHED, "furnished: full, part or no")
    condition = _list(refs.CONDITIONS, "condition, one or more of: " + ", ".join(refs.CONDITIONS), 13)
    seller_type = ChoiceField(refs.SELLER_TYPES, metadata={"description": "private or professional sellers only"})
    subtype = _list(refs.SUBTYPES, "property subtypes in immowelt's own words, lower case (penthouse, bungalow, "
                                   "loft, villa, single_family_house, terrace_house, …)", 20)
    floor = _list(refs.FLOORS, "only on: ground_floor, basement, top_floor")
    exclude_floor = _list(refs.FLOORS, "not on: ground_floor, basement, top_floor")
    project_type = _list(refs.PROJECT_TYPES, "kind of offer, one or more of: " + ", ".join(refs.PROJECT_TYPES))
    available_by = DateField(load_default=None, metadata={"description": "free on this date or earlier (YYYY-MM-DD)"})

    @validates_schema
    def _bounds(self, data, **kwargs):
        for low, high in (("min_price", "max_price"), ("min_rooms", "max_rooms"), ("min_bedrooms", "max_bedrooms"),
                          ("min_living_area", "max_living_area"), ("min_plot_area", "max_plot_area"),
                          ("min_year_built", "max_year_built")):
            if data.get(low) is not None and data.get(high) is not None and data[low] > data[high]:
                raise ValidationError(f"{low} is above {high}.", low)
        if data.get("rent_price_type") and (data.get("listing_type") or "rent") != "rent":
            raise ValidationError("rent_price_type is for listing_type=rent.", "rent_price_type")
        if data.get("rent_price_type") and data.get("min_price") is None and data.get("max_price") is None:
            raise ValidationError("rent_price_type needs min_price or max_price.", "rent_price_type")


class PropertiesSearchSchema(_Filters):
    link = SearchLinkField(required=False, load_default=None, metadata={
        "description": "a search link copied from immowelt.de (https://www.immowelt.de/classified-search?…), "
                       "in place of location and the filters"})
    sort = ChoiceField(refs.SORTS, metadata={"description": "one of: " + ", ".join(refs.SORTS) + "; default relevance"})
    page = PageField(max_page=refs.MAX_PAGE, metadata={
        "description": "page of 30 results, 1 to 333 (immowelt serves the first 10,000 results of a search)"})

    @validates_schema
    def _link_stands_alone(self, data, **kwargs):
        if not data.get("link"):
            return
        given = [name for name in ("location", "lat", "lng", "radius_km", "listing_type", "property_type", *FILTER_FIELDS)
                 if data.get(name) is not None]
        if given:
            raise ValidationError(f"The link carries its own place and filters: leave out {', '.join(given)}.", "link")


class PropertiesCountSchema(_Filters):
    pass


class PropertySchema(BaseSchema):
    id = PropertyRefField(metadata={
        "description": "Online-ID (26WGF8GLS8BY), uuid, or an immowelt.de listing / project link"})


class PropertiesBatchSchema(BaseSchema):
    ids = PropertyIdsField(metadata={
        "description": f"up to {refs.BATCH_MAX} listing ids or links, comma-separated"})


class LocationsSearchSchema(BaseSchema):
    query = QueryField(max_length=100, metadata={"description": "place name, district or postcode"})
    country = ChoiceField(["de", "at"], load_default="de", metadata={"description": "de (default) or at"})


class AgenciesSearchSchema(_Place):
    location = StrippedString(load_default=None, metadata={
        "description": "place id (AD08DE8634) or place name / postcode (Berlin, 80331); "
                       "or give lat / lng / radius_km"})
    country = ChoiceField(["de", "at"], load_default="de", metadata={
        "description": "de (default) or at: the country a place name is looked up in"})
    page = PageField(max_page=refs.AGENCIES_MAX_PAGE, metadata={
        "description": "page of 30 agencies, 1 to 333 (immowelt serves the first 10,000 agencies of a place)"})

    @validates_schema
    def _somewhere(self, data, **kwargs):
        if not data.get("location") and data.get("lat") is None:
            raise ValidationError("Give a location, or lat / lng / radius_km.", "location")


class AgencySchema(BaseSchema):
    agency = AgencyRefField(metadata={
        "description": "the 32-character id of an agency's link, or the link (https://www.immowelt.de/profil/<id>)"})


class AgencyListingsSchema(AgencySchema):
    status = ChoiceField(list(refs.AGENCY_LISTING_STATUSES), load_default="for_sale", metadata={
        "description": "for_sale (default), for_rent or new_build"})
    page = PageField(max_page=100, metadata={
        "description": "page of 30 listings, 1 to 100 (the first 3,000 listings of an agency in one status)"})


class ProjectsSearchSchema(_Place):
    property_type = CommaListField(allowed=["apartment", "house"], upper=False, metadata={
        "description": "apartment, house or both (default both)"})
    page = PageField(max_page=refs.MAX_PAGE, metadata={"description": "page of 30 projects, from 1"})


class MarketPricesSchema(BaseSchema):
    # Germany only: the site answers HTTP 500 for every Austrian place (2026-12-02).
    location = StrippedString(required=True, metadata={
        "description": "place id (AD08DE6345) or the name of a German city, district or postcode (Munich, 80331)"})
