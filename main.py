"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.

The first call opens a real Chrome for about 10 seconds: it clears
immowelt's DataDome check once and hands its cookie to the plain HTTP
calls that follow.
"""
import json
import os

from immowelt import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # a penthouse for sale in Berlin Mitte: price, rooms, m², photos, floor plans, energy certificate, seller
    save("property_berlin_penthouse.json", run(schemas.PropertySchema, api.property_details, id="25HX6GGGWV75"))

    # apartments for rent in Berlin, 30 per page, with the total
    save("search_berlin_rent.json", run(schemas.PropertiesSearchSchema, api.properties_search,
                                         location="Berlin", listing_type="rent", property_type="apartment"))

    # houses for sale in Munich under 1.5 million euros, newest first
    save("search_munich_houses.json", run(schemas.PropertiesSearchSchema, api.properties_search,
                                           location="Munich", listing_type="buy", property_type="house",
                                           max_price=1500000, sort="newest"))

    # an agency's profile: website, email, phone, team, opening hours, rating
    save("agency_engel_voelkers.json", run(schemas.AgencySchema, api.agency_details,
                                           agency="951a4ce9495e4adda728280579948063"))

    # rent and sale prices per m² in Munich, with five years of monthly history
    save("prices_munich.json", run(schemas.MarketPricesSchema, api.market_prices, location="Munich"))
