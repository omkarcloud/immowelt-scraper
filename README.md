# 🚀 Immowelt Scraper

Immowelt Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Immowelt real estate data for free.

## ✨ What Can I Get?

- 🏠 **560K+ property listings in Germany & Austria** — price & rent breakdown, rooms, m², photos, floor plans, energy class, address & GPS
- 🧑‍💼 **80K+ real estate agencies** — website, email, phone, team, opening hours, ratings & legal details
- 🏗️ **900+ new-build projects** — every unit with its price, rooms & size, plus the developer
- 📈 **€/m² prices for any German town** — rent & sale, apartments & houses, 5 years of monthly history

## 🏠 Example: A Full Immowelt Listing

```json
{
  "id": "25HX6GGGWV75",
  "link": "https://www.immowelt.de/expose/cb920bd8-3f6c-4bf9-b8f5-3cfb3bd7b89f",
  "title": "Penthouse zum Kauf - Neubau",
  "headline": "The Sky is the Limit: Penthouse-Etage mit Sky Deck der Superlative | Keine Provision!",
  "listing_type": "buy",
  "property_type": "apartment",
  "price": { "amount": 3095000, "currency": "EUR", "text": "3.095.000 €", "kind": "purchase_price", "per_sqm": 15070.36 },
  "commission": "provisionsfrei",
  "rooms": 4,
  "living_area_sqm": 205.4,
  "year_built": 2028,
  "condition": "first_time_use",
  "heating": "Fußbodenheizung",
  "energy_class": "B",
  "features": ["Einbauküche", "Personenaufzug", "Balkon", "Terrasse", "3 Schlafzimmer"],
  "location": { "street": "Boyenstraße 38", "district": "Mitte", "city": "Berlin", "postcode": "10115", "latitude": 52.5370743925975, "longitude": 13.37157801737692 },
  "images": [{ "link": "https://mms.immowelt.de/b/a/4/2/ba42d4eb-2bbe-4a19-a746-159a3928b38b.jpg", "category": "living_room" }],
  "floor_plans": [{ "link": "https://mms.immowelt.de/4/7/2/6/47266d4e-9a20-4eae-a65b-f3cd0eedd6fd.jpg", "description": "Grundriss WE41+42+43" }],
  "seller": { "name": "BEST PLACE Immobilien GmbH & Co. KG", "address": "Unter den Linden 39, 10117 Berlin", "phones": ["00493044351960"], "rating": 3.8, "review_count": 18 },
  "seller_website": "http://www.bestplace-immobilien.de/",
  "created_at": "2025-08-21T07:28:58Z"
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Immowelt Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/immowelt-scraper
cd immowelt-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

Immowelt sits behind DataDome, so the first request opens Chrome for about 10 seconds to earn its cookie. Every request after that is plain HTTP.

Running it on a server? DataDome refuses datacenter addresses. Set `IMMOWELT_PROXY=http://user:pass@host:port` to a sticky residential proxy in Germany and keep going. Your home connection needs no proxy.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/properties/details?id=25HX6GGGWV75"
```

```json
{
  "id": "25HX6GGGWV75",
  "link": "https://www.immowelt.de/expose/cb920bd8-3f6c-4bf9-b8f5-3cfb3bd7b89f",
  "title": "Penthouse zum Kauf - Neubau",
  "listing_type": "buy",
  "property_type": "apartment",
  "price": { "amount": 3095000, "currency": "EUR", "text": "3.095.000 €", "per_sqm": 15070.36 },
  "rooms": 4,
  "living_area_sqm": 205.4,
  "year_built": 2028,
  "energy_class": "B",
  "heating": "Fußbodenheizung",
  "location": { "street": "Boyenstraße 38", "district": "Mitte", "city": "Berlin", "postcode": "10115" },
  "floor_plans": [{ "link": "https://mms.immowelt.de/4/7/2/6/47266d4e-9a20-4eae-a65b-f3cd0eedd6fd.jpg", "description": "Grundriss WE41+42+43" }],
  "seller": { "name": "BEST PLACE Immobilien GmbH & Co. KG", "phones": ["00493044351960", "015110781994"], "rating": 3.8 },
  "seller_website": "http://www.bestplace-immobilien.de/",
  "created_at": "2025-08-21T07:28:58Z"
}
```

All 10 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

10 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Property Details | `/properties/details` | The full listing: price breakdown, photos, floor plans, energy certificate |
| Search Properties / Property Count | `/properties/search`, `/properties/count` | 560K+ listings with 25+ filters, 30 per page, or just the count |
| Properties by IDs | `/properties/batch` | Up to 60 listings in one call |
| Search New-Build Projects | `/projects/search` | 900+ new-build projects with price ranges and developers |
| Search Agencies | `/agencies/search` | 80K+ agencies by place or radius, 30 per page |
| Agency Details / Agency Listings | `/agencies/details`, `/agencies/listings` | An agency's contacts, team, rating and every listing |
| Market Prices | `/market/prices` | €/m² rent and sale prices with a 5-year trend |
| Search Locations | `/locations/search` | Place IDs for any city, district or postcode |

The hosted API also reads each seller's own website for emails, phones and social profiles (`website_contacts_crawl_mode`, on every endpoint above that returns a seller or an agency). This copy leaves that option out and answers without it.

## 🔍 Exploring Parameters

The same API is published on RapidAPI, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Subscribe to the free plan](https://rapidapi.com/OmkarCloud/api/best-immowelt-scraper-free-1000-calls/pricing) — 1,000 calls/month, no credit card.
2. [Try the endpoints in the playground](https://rapidapi.com/OmkarCloud/api/best-immowelt-scraper-free-1000-calls/playground) — every param is pre-filled, so you see real data in one click.
3. Copy the generated code and replace `https://best-immowelt-scraper-free-1000-calls.p.rapidapi.com` with `http://localhost:8000`. It will now run against your local API.

```python
import requests

# generated by the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/properties/details",
    params={"id": "25HX6GGGWV75"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Immowelt Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/immowelt-scraper-github-whatsapp)

[![Ask Us by Email about Immowelt Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Immowelt%20Scraper%20API&body=I%20need%20help%20using%20the%20Immowelt%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/immowelt-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/immowelt-scraper)
