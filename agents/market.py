import time
import requests
from datetime import datetime, timezone
from zoneinfo import ZoneInfo


# ==========================================================
# CONFIGURATION
# ==========================================================

IST = ZoneInfo("Asia/Kolkata")

CURRENCIES = [
    "USD",
    "CAD",
    "AUD",
    "GBP",
    "EUR",
    "SGD",
    "AED",
    "NZD",
]


# Intraday source (preferred): Yahoo Finance spot quotes, e.g. USDINR=X.
# These move during the day, unlike the daily reference feed below.
INTRADAY_HOSTS = [
    "https://query1.finance.yahoo.com",
    "https://query2.finance.yahoo.com",
]
INTRADAY_PATH = "/v8/finance/chart/{pair}?interval=5m&range=1d"
INTRADAY_LABEL = "Yahoo Finance spot (intraday)"

# Daily reference feed (fallback only: updated once a day)
PRIMARY_URL = (
    "https://open.er-api.com/v6/latest/USD"
)


# Fallback source
FALLBACK_URL = (
    "https://api.frankfurter.app/latest"
)


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 "
        "(Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 "
        "(KHTML, like Gecko) "
        "Chrome/129 Safari/537.36"
    ),
    "Accept": "application/json",
}


# ==========================================================
# TIME
# ==========================================================

def now_ist():
    return datetime.now(IST)


# ==========================================================
# INTRADAY SOURCE
# YAHOO FINANCE SPOT QUOTES
# ==========================================================

def parse_intraday_payload(payload):
    """Return (price, unix_time) from one Yahoo chart response.

    Raises RuntimeError if the payload has no usable positive price.
    """

    try:
        meta = payload["chart"]["result"][0]["meta"]
        price = float(meta["regularMarketPrice"])
        stamp = meta.get("regularMarketTime")
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise RuntimeError(
            "Unexpected intraday response shape: " + repr(error)
        )

    if price <= 0:
        raise RuntimeError("Intraday price was not positive.")

    return price, (int(stamp) if stamp else None)


def fetch_one_intraday(currency):
    pair = currency + "INR=X"
    last_error = None

    for host in INTRADAY_HOSTS:
        url = host + INTRADAY_PATH.format(pair=pair)

        try:
            response = requests.get(url, headers=HEADERS, timeout=20)
            response.raise_for_status()
            return parse_intraday_payload(response.json())
        except Exception as error:
            last_error = error

    raise RuntimeError(f"{pair}: {last_error}")


def fetch_intraday():

    print()
    print("Market Agent: trying intraday source (Yahoo Finance)")

    result = {}
    stamps = []

    for currency in CURRENCIES:
        price, stamp = fetch_one_intraday(currency)
        result[currency] = price

        if stamp:
            stamps.append(stamp)

        time.sleep(0.3)

    # Every currency must come from the same intraday source: mixing
    # live and daily numbers in one table would be misleading.
    if len(result) != len(CURRENCIES):
        raise RuntimeError("Intraday source did not return every currency.")

    # The reference time is that of the OLDEST quote, so the page never
    # claims to be fresher than its stalest number.
    oldest = min(stamps) if stamps else None
    source_timestamp = (
        datetime.fromtimestamp(oldest, timezone.utc)
        .astimezone(IST)
        .isoformat()
        if oldest else None
    )

    return {
        "is_fallback": False,
        "source": INTRADAY_LABEL,
        "source_url": "https://finance.yahoo.com/markets/currencies/",
        "source_timestamp": source_timestamp,
        "fetched_at": now_ist().isoformat(),
        "rates": result,
    }


# ==========================================================
# PRIMARY SOURCE
# OPEN EXCHANGE RATE API
# ==========================================================

def fetch_primary():

    print()
    print(
        "Market Agent: trying primary reference source"
    )

    print(
        PRIMARY_URL
    )


    response = requests.get(
        PRIMARY_URL,
        headers=HEADERS,
        timeout=30
    )


    response.raise_for_status()


    data = response.json()


    if data.get("result") != "success":

        raise RuntimeError(
            "Primary market-rate source "
            "did not return success."
        )


    rates = data.get(
        "rates",
        {}
    )


    if "INR" not in rates:

        raise RuntimeError(
            "INR missing from primary "
            "market-rate response."
        )


    usd_inr = float(
        rates["INR"]
    )


    result = {}


    for currency in CURRENCIES:


        if currency == "USD":

            result[currency] = (
                usd_inr
            )

            continue


        currency_per_usd = (
            rates.get(
                currency
            )
        )


        if not currency_per_usd:

            print(
                "Market primary missing:",
                currency
            )

            continue


        # API base = USD
        #
        # Example:
        # 1 USD = X CAD
        # 1 USD = Y INR
        #
        # Therefore:
        #
        # 1 CAD = Y / X INR

        currency_inr = (
            usd_inr
            /
            float(
                currency_per_usd
            )
        )


        result[currency] = (
            currency_inr
        )


    timestamp = (
        data.get(
            "time_last_update_utc"
        )
    )


    return {
        "is_fallback": True,

        "source":
            "Open Exchange Rates (daily fallback)",

        "source_url":
            PRIMARY_URL,

        "source_timestamp":
            timestamp,

        "fetched_at":
            now_ist().isoformat(),

        "rates":
            result,
    }


# ==========================================================
# FALLBACK
# FRANKFURTER
# ==========================================================

def fetch_fallback():

    print()
    print(
        "Market Agent: trying fallback source"
    )


    result = {}


    for currency in CURRENCIES:


        url = (
            FALLBACK_URL
            + "?from="
            + currency
            + "&to=INR"
        )


        response = requests.get(
            url,
            headers=HEADERS,
            timeout=30
        )


        response.raise_for_status()


        data = response.json()


        rates = data.get(
            "rates",
            {}
        )


        rate = rates.get(
            "INR"
        )


        if rate is None:

            print(
                "Market fallback missing:",
                currency
            )

            continue


        result[currency] = float(
            rate
        )


    if not result:

        raise RuntimeError(
            "Fallback market-rate source "
            "returned no rates."
        )


    return {
        "is_fallback": True,

        "source":
            "Frankfurter (daily fallback)",

        "source_url":
            FALLBACK_URL,

        "source_timestamp":
            None,

        "fetched_at":
            now_ist().isoformat(),

        "rates":
            result,
    }


# ==========================================================
# VALIDATION
# ==========================================================

def validate_rates(rates):

    ranges = {

        "USD":
            (70, 130),

        "CAD":
            (40, 100),

        "AUD":
            (40, 100),

        "GBP":
            (90, 180),

        "EUR":
            (80, 160),

        "SGD":
            (45, 110),

        "AED":
            (15, 40),

        "NZD":
            (30, 90),

    }


    valid = {}


    for currency, rate in rates.items():


        if currency not in ranges:

            continue


        low, high = (
            ranges[currency]
        )


        if (
            low
            <= rate
            <= high
        ):


            valid[currency] = (
                round(
                    float(rate),
                    4
                )
            )


        else:


            print(
                "Market Agent rejected:",
                currency,
                rate
            )


    return valid


# ==========================================================
# MAIN AGENT
# ==========================================================

def collect():

    print()

    print(
        "=============================="
    )

    print(
        "MARKET RATE AGENT"
    )

    print(
        "=============================="
    )


    result = None

    for name, fetcher in (
        ("intraday", fetch_intraday),
        ("daily primary", fetch_primary),
        ("daily fallback", fetch_fallback),
    ):
        try:
            candidate = fetcher()
            candidate["rates"] = validate_rates(candidate["rates"])

            if len(candidate["rates"]) != len(CURRENCIES) and name == "intraday":
                raise RuntimeError(
                    "Intraday source gave invalid/missing currencies."
                )

            if not candidate["rates"]:
                raise RuntimeError("No valid rates returned.")

            result = candidate
            print(f"Market source used: {name} -> {candidate['source']}")
            break

        except Exception as error:
            print(f"Market source '{name}' failed: {error}")

    if result is None:
        raise RuntimeError(
            "Market Agent: every market-rate source failed."
        )


    valid_rates = (
        validate_rates(
            result["rates"]
        )
    )


    if not valid_rates:


        raise RuntimeError(
            "Market Agent returned "
            "no valid INR reference rates."
        )


    result[
        "rates"
    ] = valid_rates


    print()

    print(
        "Reference market rates:"
    )


    for currency in CURRENCIES:


        if currency not in valid_rates:

            continue


        print(
            currency,
            valid_rates[
                currency
            ]
        )


    print(
        "Market Agent completed:",
        len(valid_rates),
        "rates"
    )


    return result
