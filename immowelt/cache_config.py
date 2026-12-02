"""Cache TTL per /immowelt/* endpoint (cache.py, keyed on the validated
params). Listings on immowelt.de come and go by the hour; an agency's page
and the price figures move far slower."""
from datetime import timedelta

# A search page: new listings arrive all day, and the newest-first sort is what buyers poll.
SEARCH_CACHE = timedelta(minutes=15)
# The total of a search moves with the same listings.
COUNT_CACHE = timedelta(minutes=15)
# One listing page: its price and text change rarely, its removal should show within the hour.
LISTING_CACHE = timedelta(hours=1)
# Cards by id carry the same record in short.
BATCH_CACHE = timedelta(minutes=30)
# A place's id never changes.
PLACES_CACHE = timedelta(days=7)
# The agency directory gains and loses a few agencies a week.
AGENCIES_CACHE = timedelta(hours=12)
# An agency's page: contacts, team and rating move slowly; shared by details and listings.
AGENCY_CACHE = timedelta(hours=12)
# An agency's listing ids and counts follow its listings.
AGENCY_LISTINGS_CACHE = timedelta(hours=1)
# The price figures are monthly (the answer carries their date).
MARKET_CACHE = timedelta(hours=24)
