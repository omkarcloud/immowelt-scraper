"""Raw immowelt answers -> clean dicts for every /immowelt/* endpoint. Pure
functions, no I/O.

Fixtures (immowelt/fixtures/, captured 2026-11-28 and 2026-12-02 through
German residential exits):
  cards_berlin_rent.json          30 cards of a rent search (GET /classifiedList/<ids>)
  cards_kinds.json                one card of every kind of record (plot, office, parking, auction, private, project …)
  listing_rent_apartment.html     a listing page with every section (energy certificate, documents, virtual tour)
  listing_private_rent.html       a private seller's listing (no agency, no phone)
  listing_plot_buy.html           a listing whose address is not published (district polygon, no point)
  listing_project.html            a new-build project page with its units
  listing_auction.html            a foreclosure sale
  listing_not_found.html          HTTP 410: a listing that is gone
  agency_tretter.html             an agency page with team, hours, rating
  agency_strategis.html           an agency page without rating and hours
  agency_not_found.html           HTTP 404
  agencies_berlin.json            a page of the agency directory
  agencies_past_end.json          the directory past its last page
  agency_counts.json, agency_property_ids.json   an agency's listing counts and ids
  places_muench.json, places_none.json           the place lookup
  market_munich.json              price figures of a city

Texts are German, as the site writes them. Prices are euros; a price is a
number plus the text the site shows ("2.290 €"), since "auf Anfrage" (on
request) has no number. Dates are ISO, UTC.
"""
import html
import json
import re
from urllib.parse import urlsplit

from scraper_utils.dates import iso_datetime
from scraper_utils.text import html_to_text, multiline, squashed
from scraper_utils.values import as_dict, as_list, decimal_comma_number, g, number

from immowelt import refs

_STATE = r'window\["__UFRN_%s__"\]=JSON\.parse\((".*?")\);</script>'
_COUNTRIES = {"DEU": "DE", "AUT": "AT", "DE": "DE", "AT": "AT", "Deutschland": "DE", "Österreich": "AT"}
_PRICE_KINDS = {"kaltmiete": "cold_rent", "warmmiete": "warm_rent", "kaufpreis": "purchase_price",
                "nettokaltmiete": "cold_rent", "miete": "rent", "pacht": "lease", "mindestgebot": "minimum_bid",
                "verkehrswert": "market_value"}
_DAYS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")


class NoPageData(ValueError):
    """The document carries no state object (a block page, a changed page)."""


class PageNotFound(ValueError):
    """The page's own state says the record does not exist (the site's error
    page: statusCode 410 for a listing, error.status 404 for an agency)."""


def page_state(html, name="LIFECYCLE_SERVERREQUEST"):
    """The state object an immowelt page carries:
    window["__UFRN_<name>__"]=JSON.parse("…"). None when the page has none."""
    m = re.search(_STATE % name, html or "", re.S)
    if not m:
        return None
    try:
        return json.loads(json.loads(m.group(1)))
    except ValueError:
        return None


# ---- small readers -------------------------------------------------------------------------

_ENTITY = re.compile(r"&(?:#\d+|#[xX][0-9a-fA-F]+|[A-Za-z]+\d*);")


def _text(value):
    """A one-line text. Some agencies' legal names arrive HTML-escaped
    ('&quot;meine-Stadt-Immobilien.de&quot; aavy …', 2026-12-02): plain here.
    Only a whole entity (with its ';') is read, so 'Haus&paradies' stays."""
    if isinstance(value, str) and "&" in value:
        value = _ENTITY.sub(lambda m: html.unescape(m.group(0)), value)
    return squashed(value) or None


def _name(value):
    """A name, or None for the dash some agency profiles carry in its place."""
    text = _text(value)
    return None if text and not text.strip("-–— ") else text


def _rating(value):
    """An average of 1 to 5 stars; None where the site writes 0 for an
    agency nobody has rated yet (review count 0)."""
    value = number(value)
    return value or None


_HTML_TAG = re.compile(r"</?(?:br|p|div|ul|ol|li|b|strong|i|em|span|h[1-6])\b[^>]*>", re.I)


def _long_text(value):
    """A description as plain text with its line breaks. Some sellers' texts
    arrive with <br> and other tags (a listing fed from the seller's own
    software); an arrow like '<->' in a text is not a tag and stays. A
    project's text arrives with its line breaks written out as the two
    characters backslash + n (fixtures/listing_project.html): real breaks here."""
    if isinstance(value, str) and "\\n" in value:
        value = value.replace("\\r\\n", "\n").replace("\\n", "\n")
    if isinstance(value, str) and _HTML_TAG.search(value):
        value = html_to_text(value)
    return multiline(value) or None


def _lower(value):
    return value.lower() if isinstance(value, str) and value else None


def _link(value):
    """A link, or None for the site's placeholders ('undefined', 'undefined#impressum')."""
    if not isinstance(value, str) or not value or value.startswith("undefined"):
        return None
    return "https:" + value if value.startswith("//") else value


_PORTAL_HOSTS = ("immowelt.de", "immowelt.at", "immonet.de")


def _website(value):
    """A seller's own website; None where the seller gave the portal's own
    address (a developer's project row carried https://www.immowelt.de/,
    2026-12-02): it is not the seller's site, and nothing to crawl. None too
    for an address with no real host name (http://www./ and http://x/ came
    as agencies' websites, 2026-12-02)."""
    link = _link(value)
    if not link:
        return None
    host = (urlsplit(link if "//" in link else "http://" + link).hostname or "").lower()
    labels = host.split(".")
    if len(labels) < 2 or not all(labels) or len(labels[-1]) < 2 or not labels[-1].isalpha():
        return None
    if any(host == h or host.endswith("." + h) for h in _PORTAL_HOSTS):
        return None
    return link


def _country(value):
    return _COUNTRIES.get(value, value if isinstance(value, str) and len(value) == 2 else None)


def _price_kind(label):
    return _PRICE_KINDS.get((label or "").strip().lower())


def _snake(value):
    """numberOfRooms / FIRST_TIME_USE / A_PLUS -> number_of_rooms / first_time_use / a_plus."""
    if not isinstance(value, str) or not value:
        return None
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", value).replace("-", "_").lower()


def _energy_class(value):
    """A_PLUS / A+ / B -> A+ / A+ / B."""
    if not isinstance(value, str) or not value:
        return None
    return value.upper().replace("_PLUS", "+")


# ---- a card: one row of a search, of a batch, of an agency's listings ----------------------------

def _card_price(hard_facts):
    price = as_dict(hard_facts.get("price"))
    text = _text(price.get("formatted") or price.get("value"))
    note = _text(price.get("additionalInformation") or g(price, "addition", "value"))
    value = decimal_comma_number(price.get("value")) if "€" in (price.get("value") or "") else None
    # a commercial rent may be quoted per m² alone ("12 €/m²"): then there is no total
    quoted_per_sqm = "/m²" in (price.get("modifiers") or "") or "/m²" in (price.get("value") or "")
    per_sqm = value if quoted_per_sqm else (decimal_comma_number(note) if note and "/m²" in note else None)
    amount = None if quoted_per_sqm else value
    return {
        "amount": amount,
        "currency": "EUR",
        "text": text,
        "kind": _price_kind(note),
        "per_sqm": per_sqm,
        "is_on_request": bool(text) and value is None,
    }


def _price_rows(rows):
    out = []
    for row in as_list(rows):
        row = as_dict(row)
        text = _text(row.get("value") or row.get("amount"))
        name = _text(row.get("label"))
        if name or text:
            out.append({"name": name, "kind": _price_kind(name), "amount": decimal_comma_number(text), "text": text})
    return out


def _facts(hard_facts):
    out = []
    for fact in as_list(hard_facts.get("facts")):
        fact = as_dict(fact)
        if fact.get("type") or fact.get("value"):
            out.append({"type": _snake(fact.get("type")), "text": _text(fact.get("value"))})
    return out


def _fact(hard_facts, kind):
    for fact in as_list(hard_facts.get("facts")):
        if as_dict(fact).get("type") == kind:
            return decimal_comma_number(fact.get("splitValue") or fact.get("value"))
    return None


def _address(location, with_point=True):
    location = as_dict(location)
    address = as_dict(location.get("address"))
    geometry = as_dict(location.get("geometry"))
    point = geometry.get("coordinates") if geometry.get("type") == "Point" else None
    return {
        "street": _text(address.get("street")),
        "district": _text(address.get("district")),
        "city": _text(address.get("city")),
        "postcode": _text(address.get("zipCode")),
        "country": _country(address.get("country")),
        "is_address_published": location.get("isAddressPublished"),
        **({
            # the site gives a point only for a published address; otherwise the district's outline
            "latitude": point[1] if isinstance(point, list) and len(point) == 2 else None,
            "longitude": point[0] if isinstance(point, list) and len(point) == 2 else None,
        } if with_point else {}),
    }


def _images(items):
    out = []
    for item in as_list(items):
        item = as_dict(item)
        if item.get("url"):
            out.append({"link": item["url"], "description": _text(item.get("description") or item.get("title")),
                        "category": _lower(g(item, "classification", "name"))})
    return out


def _seller(provider, full=True):
    provider = as_dict(provider)
    agency = as_dict(provider.get("intermediaryCard"))
    contact = as_dict(provider.get("contactCard"))
    rating = as_dict(provider.get("rating"))
    is_private = bool(provider.get("isPrivateOwner"))
    link = _link(provider.get("profileUrl")) or _link(agency.get("logoHref"))
    badges = as_list(provider.get("badges")) or ([provider["badge"]] if provider.get("badge") else [])
    return {
        "name": _text(agency.get("title")) or (_text(contact.get("title")) if is_private else None),
        "type": "private" if is_private else (_lower(provider.get("publisherType")) or "professional"),
        "is_private": is_private,
        "agency_id": refs.agency_id_of_link(link),
        "link": link,
        "contact_name": _text(contact.get("title")) if not is_private or agency.get("title") else None,
        "contact_photo": _link(contact.get("logoUrl")),
        "logo": _link(agency.get("logoUrl")),
        "address": _text(provider.get("address")),
        "phones": [p for p in (_text(p) for p in as_list(provider.get("phoneNumbers"))) if p],
        "rating": _rating(rating.get("rating")),
        "review_count": number(rating.get("reviews")),
        "badges": [{"name": _text(as_dict(b).get("title")), "duration": _text(as_dict(b).get("duration"))}
                   for b in badges if as_dict(b).get("title")],
        **({"legal_information": [t for t in (_text(x) for x in as_list(provider.get("agencyLegalInformations"))) if t]}
           if full else {}),
        "imprint_link": _link(provider.get("imprintUrl")),
        "fee_schedule_link": _link(provider.get("feeUrl")),
    }


def _tags(tags):
    tags = as_dict(tags)
    return {
        "is_new": tags.get("isNew"),
        "has_brokerage_fee": tags.get("hasBrokerageFee"),
        "has_floor_plan": tags.get("hasFloorPlan"),
        "has_virtual_tour": tags.get("hasVirtualTour"),
        "has_video": tags.get("hasVideo"),
    }


def parse_card(card):
    """One listing card (an item of GET /classifiedList/<ids>) -> a row."""
    card = as_dict(card)
    meta = as_dict(card.get("metadata"))
    raw = as_dict(card.get("rawData"))
    hard = as_dict(card.get("hardFacts"))
    tracking = as_dict(card.get("tracking"))
    main = as_dict(card.get("mainDescription"))
    surface = as_dict(raw.get("surface"))
    images = _images(g(card, "gallery", "images"))
    for image in images:
        image.pop("category")
    legacy = meta.get("legacyId")
    return {
        "id": meta.get("id") or card.get("id"),
        "legacy_id": legacy if legacy and legacy != (meta.get("id") or card.get("id")) else None,
        "link": _link(card.get("url")),
        "title": _text(hard.get("title")),
        "headline": _text(main.get("headline")),
        "description": _long_text(main.get("description")),
        "listing_type": _lower(raw.get("distributionType")),
        "property_type": _lower(raw.get("propertyType")),
        "property_subtype": _lower(raw.get("propertySubType")),
        "is_project": card.get("display") == "project",
        "price": _card_price(hard),
        "prices": _price_rows(hard.get("prices")),
        "rooms": number(raw.get("nbroom")) if raw.get("nbroom") is not None else _fact(hard, "numberOfRooms"),
        "bedrooms": number(raw.get("nbbedroom")),
        "living_area_sqm": number(surface.get("main")),
        "plot_area_sqm": number(surface.get("plot")),
        "facts": _facts(hard),
        "highlights": [t for t in (_text(x) for x in as_list(hard.get("titleAdditions"))) if t],
        "energy_class": _energy_class(card.get("energyClass") or tracking.get("energy_certificate")),
        "condition": _lower(tracking.get("building_state")),
        "features": [t for t in (_text(as_dict(x).get("value")) for x in as_list(g(card, "features", "preview"))) if t],
        "location": {**_address(card.get("location"), with_point=False),      # a card carries no point
                     "place_ids": [p.get("id") for p in as_list(raw.get("geoIdHierarchy")) if as_dict(p).get("id")]},
        "image": images[0]["link"] if images else None,
        "images": images,
        **_tags(card.get("tags")),
        "seller": _seller(card.get("provider"), full=False),
        "seller_website": _website(g(card, "provider", "website")),
        "created_at": iso_datetime(meta.get("creationDate")),
        "updated_at": iso_datetime(meta.get("updateDate")),
    }


def parse_cards(cards, order=None):
    """Cards -> rows, in the order of `order` (the ids of the search page) when given.
    A card named twice in `order` (by its Online-ID and by its uuid) comes once."""
    rows = [parse_card(card) for card in as_list(cards) if isinstance(card, dict)]
    if not order:
        return rows
    by_id = {}
    for card, row in zip([c for c in as_list(cards) if isinstance(c, dict)], rows):
        for key in (row["id"], row["legacy_id"], card.get("id")):
            if key:
                by_id.setdefault(str(key).lower(), row)
    out = []
    for i in order:
        row = by_id.get(i.lower())
        if row is not None and not any(row is placed for placed in out):
            out.append(row)
    return out


# ---- a listing page ---------------------------------------------------------------------------

def _price_value(node):
    node = as_dict(node)
    main = as_dict(g(node, "value", "main"))
    alt = as_dict(g(node, "value", "alt"))
    text = _text(main.get("value"))
    name = _text(g(node, "label", "main"))
    return {"name": name, "kind": _price_kind(name),
            "amount": decimal_comma_number(text) if text and "€" in text else None, "text": text,
            "per_sqm": decimal_comma_number(alt.get("value")) if alt.get("value") else None}


def _note_text(note):
    """The text of a price note. A note that holds price rows in place of a
    text ("Weitere Kosten": Miete pro Stellplatz 80 €) is written out as
    'name: value' per row."""
    note = as_dict(note)
    if note.get("text"):
        return _text(note.get("text"))
    rows = [_price_value(d) for d in as_list(note.get("details"))]
    return "; ".join(": ".join(part for part in (r["name"], r["text"]) if part)
                     for r in rows if r["name"] or r["text"]) or None


def _listing_price(section, hard):
    section = as_dict(section)
    base = as_dict(section.get("base"))
    main = _price_value(base.get("main")) if base.get("main") else None
    card = _card_price(hard)
    if main is None or (main["amount"] is None and card["amount"] is not None):
        price = card
    else:
        price = {"amount": main["amount"], "currency": "EUR", "text": main["text"],
                 "kind": main["kind"], "per_sqm": main["per_sqm"],
                 "is_on_request": bool(main["text"]) and main["amount"] is None}
    rows = ([main] if main else []) + [_price_value(d) for d in as_list(base.get("details"))]
    for row in rows:
        row.pop("per_sqm", None)
    fee = as_dict(base.get("commissionFee"))
    return price, rows, {
        "commission": _text(fee.get("value")),
        "price_notes": [{"name": _text(as_dict(a).get("label")), "text": _note_text(a)}
                        for a in as_list(section.get("additional")) if as_dict(a).get("label") or as_dict(a).get("text")],
        "price_remark": _long_text(section.get("note")),
    }


def _named(items):
    return [{"name": _text(as_dict(i).get("label")), "type": _snake(as_dict(i).get("type")),
             "value": _text(as_dict(i).get("value"))}
            for i in as_list(items) if as_dict(i).get("value") is not None]


def _energy(section):
    section = as_dict(section)
    features = _named(section.get("features"))

    def of(kind):
        return next((f["value"] for f in features if f["type"] == kind), None)

    certificates = []
    for cert in as_list(section.get("certificates")):
        cert = as_dict(cert)
        scale = as_dict((as_list(cert.get("scales")) or [None])[0])
        certificates.append({
            "name": _text(cert.get("name")),
            "efficiency_class": _energy_class(g(scale, "efficiencyClass", "rating")),
            "values": [{"name": _text(as_dict(v).get("label")), "value": _text(as_dict(v).get("value"))}
                       for v in as_list(scale.get("values"))],
            "details": _named(cert.get("features")),
        })
    return {
        "year_built": number(of("year_of_construction")),
        "condition_text": of("state"),
        "heating": of("heating_system"),
        "energy_source": of("energy_source"),
        "energy_class": next((c["efficiency_class"] for c in certificates if c["efficiency_class"]), None),
        "energy_details": features,
        "energy_certificates": certificates,
    }


def _units(units):
    units = as_dict(units)
    rows = []
    for unit in as_list(units.get("units")):
        unit = as_dict(unit)
        tracking = as_dict(unit.get("trackingItem"))
        rows.append({
            "id": unit.get("id"),
            "link": _link(unit.get("url")),
            "title": _text(unit.get("title")),
            "subtitle": _text(unit.get("subTitle")),
            "price": number(tracking.get("price")),
            "currency": tracking.get("currency") or "EUR",
            "rooms": number(unit.get("rooms")),
            "energy_class": _energy_class(tracking.get("energy_certificate")),
            "features": [t for t in (_text(as_dict(x).get("value")) for x in as_list(g(unit, "features", "preview"))) if t],
            "image": _link(unit.get("thumbnail")),
        })
    return {"project_name": _text(units.get("projectName")), "availability": _text(units.get("availability")),
            "units": rows}


def parse_listing(html):
    """A listing page (/expose/<id>, /projekte/expose/<id>) -> the full record."""
    state = page_state(html)
    data = g(state, "app_demand_referral_cldp", "data", "classified")
    if not isinstance(data, dict):
        raise NoPageData("the listing page carries no listing data")
    if data.get("statusCode") in (404, 410) or (not data.get("id") and "statusCode" in data):
        raise PageNotFound("the listing does not exist, or is no longer online")
    meta = as_dict(data.get("metadata"))
    raw = as_dict(data.get("rawData"))
    sections = as_dict(data.get("sections"))
    hard = as_dict(sections.get("hardFacts"))
    medias = as_dict(g(data, "domains", "medias"))
    contact = as_dict(data.get("contactSections"))
    tracking = as_dict((as_list(g(data, "tracking", "av_items")) or [None])[0])
    price, price_rows, price_more = _listing_price(sections.get("price"), hard)
    energy = _energy(sections.get("energy"))
    images = _images(medias.get("images"))
    floor_plans = _images(medias.get("floorplans"))
    units = _units(data.get("units")) if data.get("units") else None
    legacy = meta.get("legacyId") or contact.get("legacyId")
    keys = {(_text(as_dict(k).get("label")) or ""): _text(as_dict(k).get("value")) for k in as_list(g(sections, "key", "keys"))}
    is_project = bool(meta.get("isNewBuildProject"))
    listing_id = data.get("id")
    canonical = _link(g(data, "seo", "headInfo", "canonical"))
    features = as_dict(sections.get("features"))
    return {
        "id": listing_id,
        "legacy_id": legacy if legacy and legacy != listing_id else None,
        "link": canonical,
        "reference_number": keys.get("Referenznummer"),
        "title": _text(hard.get("title")),
        "headline": _text(g(sections, "mainDescription", "headline") or g(sections, "description", "headline")),
        "description": _long_text(g(sections, "mainDescription", "description")),
        "location_description": _long_text(g(sections, "areaDescription", "description")
                                           or hard.get("locationDescription")),
        "more_information": _long_text(g(sections, "extendedInfoDescription", "description")),
        "listing_type": _lower(raw.get("distributionType")),
        "listing_subtype": _lower(next(iter(as_dict(raw.get("distributionSubType")).values()), None)),
        "property_type": _lower(raw.get("propertyType")),
        "is_project": is_project,
        "price": price,
        "prices": price_rows,
        **price_more,
        "rooms": _fact(hard, "numberOfRooms"),
        "living_area_sqm": _fact(hard, "livingSpace"),
        "plot_area_sqm": _fact(hard, "plotSpace"),
        "facts": _facts(hard),
        "highlights": [t for t in (_text(x) for x in as_list(hard.get("titleAdditions"))) if t],
        "condition": _lower(tracking.get("building_state")),
        **energy,
        "features": [t for t in (_text(as_dict(x).get("value")) for x in as_list(features.get("preview"))) if t],
        "feature_groups": [{"name": _text(as_dict(c).get("title")),
                            "items": [t for t in (_text(as_dict(e).get("value")) for e in as_list(as_dict(c).get("elements"))) if t]}
                           for c in as_list(g(features, "details", "categories"))],
        "detected_features": [t for t in (_text(as_dict(x).get("value")) for x in as_list(data.get("aiEnrichments"))) if t],
        "location": {**_address(sections.get("location")),
                     "place_ids": [p.get("id") for p in as_list(raw.get("geoIdHierarchy")) if as_dict(p).get("id")]},
        "image": images[0]["link"] if images else None,
        "images": images,
        "floor_plans": [{"link": f["link"], "description": f["description"]} for f in floor_plans],
        "videos": [{"link": _link(as_dict(v).get("url")), "title": _text(as_dict(v).get("title"))}
                   for v in as_list(medias.get("videos")) if as_dict(v).get("url")],
        "virtual_tours": [{"link": _link(as_dict(v).get("url")), "title": _text(as_dict(v).get("title")),
                           "provider": _lower(as_dict(v).get("provider"))}
                          for v in as_list(medias.get("virtualTours")) if as_dict(v).get("url")],
        "documents": [{"name": _text(as_dict(f).get("title")), "link": _link(as_dict(f).get("url"))}
                      for f in as_list(g(sections, "documents", "files")) if as_dict(f).get("url")],
        **_tags(data.get("tags")),
        "project": units,
        "seller": _seller(contact.get("provider")),
        "seller_website": _website(g(contact, "provider", "website")),
        "created_at": iso_datetime(meta.get("creationDate")),
        "updated_at": iso_datetime(meta.get("updateDate")),
    }


# ---- an agency page ---------------------------------------------------------------------------

def _postal(address):
    address = as_dict(address)
    return {"street": _text(address.get("street")), "postcode": _text(address.get("postalCode")),
            "city": _text(address.get("locality")), "region": _text(address.get("region")),
            "country": _country(address.get("country"))}


def _clock(value):
    return value[:5] if isinstance(value, str) and len(value) >= 5 else None


def _hours(rows):
    out = []
    for row in sorted((as_dict(r) for r in as_list(rows)),
                      key=lambda r: _DAYS.index(r["day"]) if r.get("day") in _DAYS else 9):
        if not row.get("day"):
            continue
        slots = [{"opens": _clock(row.get(f"{part}Open")), "closes": _clock(row.get(f"{part}Close")),
                  "is_by_appointment": bool(row.get(f"is{part.capitalize()}AppointmentOnly"))}
                 for part in ("morning", "afternoon") if row.get(f"{part}Open") or row.get(f"{part}Close")]
        out.append({"day": row["day"].lower(), "slots": slots})
    return out


def _person_name(person):
    return _text(" ".join(p for p in (as_dict(person).get("firstName"), as_dict(person).get("lastName")) if p))


def parse_agency(html, agency):
    """An agency page (/profil/<id>) -> (record, customer_id). The numeric
    customer id is what the site's own listing calls of this agency take."""
    data = g(page_state(html), "app_supply_profile", "data")
    if isinstance(data, dict) and g(data, "error", "status") in (404, 410):
        raise PageNotFound("the agency does not exist")
    if not isinstance(data, dict) or not isinstance(data.get("agencyData"), dict):
        raise NoPageData("the agency page carries no agency data")
    agency_data = data["agencyData"]
    profile = as_dict(agency_data.get("profile"))
    page = as_dict(agency_data.get("profilePage"))
    info = as_dict(profile.get("agencyInfo"))
    contact = as_dict((as_list(profile.get("contactPoint")) or [None])[0])
    # every country has its key, null where the agency has no block there ("be": null, "fr": null)
    legal = as_dict(g(profile, "legalInformation", "countrySpecific", "de")
                    or next((v for v in as_dict(g(profile, "legalInformation", "countrySpecific")).values() if v), None))
    rating = as_dict(page.get("rating"))
    location = as_dict(profile.get("location"))
    description = as_dict(g(profile, "description", "text"))
    record = {
        "id": agency,
        "link": refs.agency_link(agency),
        "name": _name(info.get("companyName")),
        "legal_name": _name(g(info, "agencyLegalInformation", "legalCompanyName") or legal.get("legalName")),
        "type": _lower(profile.get("intermediaryType")),
        "description": _long_text(description.get("de") or next((v for v in description.values() if v), None)),
        "logo": _link(g(agency_data, "medias", "logo", "url")),
        "cover_image": _link(g(agency_data, "medias", "hero", "url")),
        "website": _website(g(profile, "links", "website", "url")),
        "email": _text(contact.get("email")),
        "phone": _text(contact.get("telephone")),
        "mobile": _text(contact.get("mobile")),
        "address": _postal(location.get("address")),
        "latitude": number(g(location, "geoData", "latitude")),
        "longitude": number(g(location, "geoData", "longitude")),
        "main_contact": {"name": _person_name(page.get("mainContactPerson")),
                         "salutation": _lower(g(page, "mainContactPerson", "salutation"))}
                        if page.get("mainContactPerson") else None,
        "team": [{"name": _person_name(m), "salutation": _lower(as_dict(m).get("salutation")),
                  "role": _text(as_dict(m).get("role")), "email": _text(as_dict(m).get("email")),
                  "phone": _text(as_dict(m).get("telephone")), "mobile": _text(as_dict(m).get("mobile")),
                  "photo": _link(g(m, "picture", "url"))}
                 for m in as_list(page.get("teamMembers"))],
        "opening_hours": _hours(profile.get("openingHours")),
        "languages": [as_dict(x).get("isoCode") for x in as_list(profile.get("spokenLanguages")) if as_dict(x).get("isoCode")],
        "memberships": [as_dict(x).get("name") for x in as_list(profile.get("memberships")) if as_dict(x).get("name")],
        "services": [_lower(as_dict(x).get("name")) for x in as_list(profile.get("services")) if as_dict(x).get("name")],
        "badges": [{"name": as_dict(b).get("badge"), "level": as_dict(b).get("level")}
                   for b in as_list(page.get("badges")) if as_dict(b).get("badge")],
        "rating": _rating(rating.get("ratingsAverage")),
        "review_count": number(rating.get("ratingsCount")),
        "rating_categories": [{"name": _lower(as_dict(c).get("category")), "rating": number(as_dict(c).get("ratingAverage"))}
                              for c in as_list(rating.get("categories"))],
        "praises": [{"name": _lower(as_dict(p).get("category")), "count": number(as_dict(p).get("numberOfPraises"))}
                    for p in as_list(rating.get("praises"))],
        "last_review_at": iso_datetime(rating.get("mostRecentReviewDate")),
        "legal": {
            "name": _name(legal.get("legalName")),
            "representative": _text(legal.get("legalRepresentative")),
            "vat_number": _text(legal.get("vatNumber")),
            "registration_number": _text(legal.get("legalRegistrationNumber")),
            "registration_court": _text(legal.get("registrationCourt")),
            "licensing_authority": _long_text(legal.get("registrationIssuer")),
            "supervisory_authority": _long_text(legal.get("controllingAuthority")),
            "email": _text(legal.get("email")),
            "phone": _text(legal.get("telephone")),
            "fax": _text(legal.get("telefax")),
            "website": _website(legal.get("website")),
            "address": _postal(legal.get("address")),
            "remarks": _long_text(legal.get("remarks")) if legal.get("remarks") not in (None, "None") else None,
        } if legal else None,
    }
    return record, (str(data["customerId"]) if data.get("customerId") else None)


def parse_agency_counts(data):
    data = as_dict(data)
    return {public: number(data.get(key)) for public, key in refs.AGENCY_COUNT_KEYS.items()}


def parse_agency_property_ids(rows):
    return [as_dict(r).get("id") for r in as_list(rows) if as_dict(r).get("id")]


# ---- the agency directory ---------------------------------------------------------------------

def parse_agencies(data):
    """A page of the agency directory -> (rows, total)."""
    rows = []
    for item in as_list(as_dict(data).get("data")):
        item = as_dict(item)
        links = {as_dict(u).get("portal"): as_dict(u).get("url") for u in as_list(item.get("profileUrls"))}
        link = _link(links.get("ImmoWelt")) or _link(links.get("ImmoWeltAu"))
        point = as_dict(g(item, "location", "point"))
        rows.append({
            "id": refs.agency_id_of_link(link),
            "link": link,
            "name": _name(item.get("companyName")),
            "type": _lower(item.get("intermediaryType")),
            "logo": _link(g(item, "logo", "url")),
            "address": {k: v for k, v in _postal(g(item, "location", "address")).items() if k != "region"},
            "latitude": number(point.get("lat")),
            "longitude": number(point.get("lon")),
            "immonet_link": _link(links.get("Immonet")),
            "updated_at": iso_datetime(item.get("timestamp")),
        })
    return rows, number(g(data, "metadata", "total"))


# ---- places -----------------------------------------------------------------------------------

_PLACE_TYPES = {"AD02": "country", "AD04": "state", "AD06": "county", "AD08": "city", "AD09": "district",
                "NBH1": "neighbourhood", "NBH2": "neighbourhood", "NBH3": "neighbourhood", "STRT": "street",
                "POCO": "postcode"}


def parse_places(items):
    out = []
    for item in as_list(items):
        item = as_dict(item)
        if not item.get("id"):
            continue
        labels = [t for t in (_text(x) for x in as_list(item.get("labels"))) if t]
        coordinates = as_dict(item.get("coordinates"))
        out.append({
            "id": item["id"],
            "name": labels[0] if labels else None,
            "type": _PLACE_TYPES.get(item.get("type_key"), _lower(item.get("type_key"))),
            "country": refs.place_country(item["id"]) and refs.place_country(item["id"]).upper(),
            "latitude": number(coordinates.get("lat")),
            "longitude": number(coordinates.get("lng")),
            "postcodes": [p for p in as_list(item.get("postal_codes")) if p],
        })
    return out


# ---- prices -----------------------------------------------------------------------------------

def _market_side(side, kind):
    figures = as_dict(as_dict(side).get(kind))
    if not figures:
        return None
    return {
        "price_per_sqm": number(figures.get("price")),
        "price_per_sqm_low": number(figures.get("priceLow")),
        "price_per_sqm_high": number(figures.get("priceHigh")),
        "change_1_month_percent": number(figures.get("evolution1Month")),
        "change_6_months_percent": number(figures.get("evolution6Month")),
        "change_1_year_percent": number(figures.get("evolution1Year")),
        "change_5_years_percent": number(figures.get("evolution5Years")),
        "index": [{"date": as_dict(p).get("date"), "city": number(as_dict(p).get("city")),
                   "region": number(as_dict(p).get("region"))} for p in as_list(figures.get("chart"))],
    }


def parse_market(data, place):
    """Price figures of a place -> the record, or None when the site has none for it."""
    data = as_dict(data)
    if not data.get("rent") and not data.get("sell"):
        return None
    return {
        "place_id": place,
        "city": _text(data.get("cityName")),
        "region": _text(g(data, "rent", "regionName") or g(data, "sell", "regionName")),
        "price_date": data.get("priceDate"),
        "currency": "EUR",
        "rent": {"apartment": _market_side(data.get("rent"), "apartment"),
                 "house": _market_side(data.get("rent"), "house")},
        "sale": {"apartment": _market_side(data.get("sell"), "apartment"),
                 "house": _market_side(data.get("sell"), "house")},
        "link": _link(data.get("pricePagesUrl")),
    }
