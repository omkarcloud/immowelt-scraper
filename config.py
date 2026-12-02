"""Configuration for the Immowelt Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT             port the API listens on (default 8000)
    IMMOWELT_PROXY   proxy URL for every request, e.g. http://user:pass@host:port
                     (default: none, requests go out from your own connection).
                     immowelt sits behind DataDome: the scraper opens it once in
                     a real Chrome (patchright) to earn its cookie, then carries
                     on over plain HTTP from the same address. A home connection
                     works as it is. On a server, set a sticky residential proxy
                     in Germany: DataDome refuses datacenter addresses, and the
                     cookie only works from the address that earned it.
    CACHE            0 fetches anew on every call (default 1: an answer is kept in memory for
                     a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

IMMOWELT_PROXY = os.environ.get("IMMOWELT_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
IMMOWELT_EXIT = IMMOWELT_PROXY      # the exit every session leaves through: your proxy, or direct
IMMOWELT_IDENTITY_MAX_AGE = 45 * 60
IMMOWELT_MINTS_PER_MINUTE = 6
IMMOWELT_MINT_ATTEMPTS = 3
IMMOWELT_OPEN_EXIT = IMMOWELT_PROXY      # the service's 'direct' exit: in a direct run, your proxy, or direct
IMMOWELT_PAGE_EXIT = IMMOWELT_PROXY      # the service's 'de' exit: in a direct run, your proxy, or direct
IMMOWELT_PAGE_EXITS = 6
MAX_RETRIES = 3
RETRY_BACKOFF = 2
def burst_slots(share):
    return share


def exit_geo(proxy, timeout=12):
    """Geo of a proxy's exit IP, looked up THROUGH the proxy (ip-api.com, free
    tier, keyed per exit IP so the quota is never shared). Returns the dict
    {countryCode, regionName, city, lat, lon, timezone, query, proxy, hosting}
    or None on any failure — callers keep their configured/system timezone then.
    `proxy` / `hosting` are ip-api's flags for a known proxy address and for
    a server network (exit_pools.py reads them); lat/lon are camoufox's
    geolocation when its own GeoIP database does not know the exit
    (camoufox_driver.geo_fallback)."""
    try:
        import requests
        r = requests.get(
            "http://ip-api.com/json/?fields=status,countryCode,regionName,city,lat,lon,timezone,query,proxy,hosting",
            proxies={"http": proxy, "https": proxy}, timeout=timeout)
        d = r.json()
        if d.get("status") == "success" and d.get("timezone"):
            return d
    except Exception:
        pass
    return None

