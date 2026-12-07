
import html
import re
import requests

from datetime import datetime
from html.parser import HTMLParser
from zoneinfo import ZoneInfo


# ==========================================================
# CONFIGURATION
# ==========================================================

IST = ZoneInfo("Asia/Kolkata")

BANK_NAME = "ICICI Bank"
RATE_TYPE = "TT Selling / Outward Remittance"

SOURCE_URL = (
    "https://www.icici.bank.in/"
    "corporate/global-markets/forex/forex-card-rate"
)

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

CURRENCY_NAMES = {
    "USD": ["United States Dollar", "US Dollar"],
    "CAD": ["Canadian Dollar"],
    "AUD": ["Australian Dollar"],
    "GBP": ["Great Britain Pound", "British Pound"],
    "EUR": ["Euro"],
    "SGD": ["Singapore Dollar"],
    "AED": ["U.A.E Dirham", "UAE Dirham", "U.A.E. Dirham"],
    "NZD": ["New Zealand Dollar"],
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/129.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,"
        "application/xml;q=0.9,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


# ==========================================================
# HTML TABLE PARSER
# ==========================================================

class ICICITableParser(HTMLParser):
    """
    Reads HTML table rows and preserves empty cells.

    Expected data columns:
        0 Currency
        1 TT Buying
        2 Bills Buying
        3 Currency Notes Buying
        4 Forex Prepaid Buying
        5 TT Selling
        6 Bills Selling
        7 Currency Notes Selling
        8 Forex Prepaid Selling
        9 Demand Draft
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.current_row = None
        self.current_cell = None
        self.in_cell = False

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()

        if tag == "tr":
            self.current_row = []

        elif tag in ("td", "th") and self.current_row is not None:
            self.current_cell = []
            self.in_cell = True

        elif tag == "br" and self.in_cell:
            self.current_cell.append(" ")

    def handle_data(self, data):
        if self.in_cell and self.current_cell is not None:
            self.current_cell.append(data)

    def handle_endtag(self, tag):
        tag = tag.lower()

        if tag in ("td", "th") and self.in_cell:
            value = " ".join(self.current_cell or [])
            value = re.sub(r"\s+", " ", value).strip()

            self.current_row.append(value)
            self.current_cell = None
            self.in_cell = False

        elif tag == "tr" and self.current_row is not None:
            if self.current_row:
                self.rows.append(self.current_row)

            self.current_row = None


# ==========================================================
# TIME
# ==========================================================

def now_ist():
    return datetime.now(IST)


# ==========================================================
# DOWNLOAD PAGE
# ==========================================================

def download_page():
    print()
    print("================================")
    print("ICICI BANK AGENT")
    print("================================")

    print("Downloading official Forex Rates page")
    print(SOURCE_URL)

    response = requests.get(
        SOURCE_URL,
        headers=HEADERS,
        timeout=60,
    )

    response.raise_for_status()

    page = response.text

    if len(page) < 1000:
        raise RuntimeError(
            "ICICI returned an unexpectedly small page."
        )

    print("Page downloaded successfully")
    print("HTTP:", response.status_code)
    print("Characters:", len(page))

    return page


# ==========================================================
# HTML TO TEXT
# ==========================================================

def html_to_text(page):
    text = re.sub(
        r"<script\b[^>]*>.*?</script>",
        " ",
        page,
        flags=re.IGNORECASE | re.DOTALL,
    )

    text = re.sub(
        r"<style\b[^>]*>.*?</style>",
        " ",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )

    text = re.sub(
        r"<[^>]+>",
        " ",
        text,
    )

    text = html.unescape(text)

    text = (
        text.replace("\u00a0", " ")
        .replace("\u202f", " ")
        .replace("\u2009", " ")
    )

    return re.sub(r"\s+", " ", text).strip()


# ==========================================================
# SOURCE DATE AND TIME
# ==========================================================

def extract_source_date(text):
    patterns = [
        r"\bLast\s+Updated\s+on\s*:?\s*"
        r"(\d{1,2})[-/](\d{1,2})[-/](20\d{2})",

        r"\bDate\s*:\s*"
        r"(\d{1,2})[-/](\d{1,2})[-/](20\d{2})",

        r"\b(\d{1,2})[-/](\d{1,2})[-/](20\d{2})\b",
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)

        if not match:
            continue

        day = int(match.group(1))
        month = int(match.group(2))
        year = int(match.group(3))

        try:
            parsed = datetime(year, month, day)
            return parsed.strftime("%Y-%m-%d")
        except ValueError:
            continue

    return None


def extract_source_time(text):
    patterns = [
        r"\bLast\s+Updated\s+on\s*:?.{0,40}?"
        r"(\d{1,2}:\d{2}(?::\d{2})?\s*[AP]M)",

        r"\bTime\s*:\s*"
        r"(\d{1,2}:\d{2}(?::\d{2})?\s*[AP]M)",
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)

        if match:
            return match.group(1).strip().upper()

    return None


# ==========================================================
# STATUS
# ==========================================================

def determine_status(source_date):
    if not source_date:
        return "date_unverified"

    today = now_ist().strftime("%Y-%m-%d")

    return "current" if source_date == today else "stale"


# ==========================================================
# VERIFY TABLE HEADERS
# ==========================================================

def verify_rate_table(text):
    required_headers = [
        "TT Buying",
        "TT Selling",
        "Bank Buying Rate",
        "Bank Selling Rate",
    ]

    for header in required_headers:
        if header.lower() not in text.lower():
            raise RuntimeError(
                f"ICICI expected rate header not found: {header}"
            )

    print("ICICI TT Selling Rate header verified.")


# ==========================================================
# CURRENCY MATCHING
# ==========================================================

def currency_cell_matches(cell, currency):
    normalized = re.sub(
        r"[^a-z0-9]",
        "",
        cell.lower(),
    )

    if currency.lower() not in normalized:
        return False

    for name in CURRENCY_NAMES[currency]:
        name_normalized = re.sub(
            r"[^a-z0-9]",
            "",
            name.lower(),
        )

        if name_normalized in normalized:
            return True

    return False


# ==========================================================
# NUMBER PARSING
# ==========================================================

def parse_rate(value):
    if value is None:
        return None

    value = (
        value.replace(",", "")
        .replace("\u00a0", "")
        .strip()
    )

    if not value or value.lower() in ("null", "n/a", "-", "--"):
        return None

    match = re.fullmatch(
        r"\d+(?:\.\d+)?",
        value,
    )

    if not match:
        return None

    return float(value)


# ==========================================================
# EXTRACT TT SELLING RATE FROM HTML TABLE
# ==========================================================

def extract_currency_rate(page, currency):
    parser = ICICITableParser()
    parser.feed(page)

    for row in parser.rows:
        if not row:
            continue

        if not currency_cell_matches(row[0], currency):
            continue

        print(f"ICICI {currency} table row:", row)

        # Currency is cell 0.
        # TT Selling is cell 5.
        if len(row) <= 5:
            print(
                f"ICICI {currency}: insufficient table columns "
                f"({len(row)} cells)"
            )
            break

        rate = parse_rate(row[5])

        if rate is None:
            print(
                f"ICICI {currency}: TT Selling cell is blank "
                f"or invalid: {row[5]!r}"
            )
            return None

        print(
            f"ICICI {currency} TT Selling Rate: {rate}"
        )

        return rate

    # Fallback for pages where table markup is not standard.
    print(
        f"ICICI {currency}: standard table row not found. "
        "Trying text fallback."
    )

    text = html_to_text(page)

    names = CURRENCY_NAMES[currency]

    for name in names:
        pattern = re.compile(
            rf"{re.escape(name)}\s*\(\s*{currency}\s*\)"
            rf"(.*?)(?="
            rf"(?:United States Dollar|Euro|Great Britain Pound|"
            rf"Australian Dollar|Canadian Dollar|Singapore Dollar|"
            rf"U\.?A\.?E\.?\s*Dirham|New Zealand Dollar)"
            rf"\s*\(?[A-Z]{{3}}\)?"
            rf"|$)",
            re.IGNORECASE,
        )

        match = pattern.search(text)

        if not match:
            continue

        values = re.findall(
            r"\b\d+(?:\.\d+)?\b",
            match.group(1),
        )

        print(
            f"ICICI {currency} fallback values:",
            values[:10],
        )

        # Four buying values precede TT Selling.
        if len(values) >= 5:
            rate = float(values[4])

            print(
                f"ICICI {currency} TT Selling Rate: {rate}"
            )

            return rate

    print("ICICI missing currency:", currency)
    return None


# ==========================================================
# BUILD STANDARD RECORD
# ==========================================================

def build_record(currency, rate, source_date, source_time):
    fetched = now_ist()

    return {
        "date": fetched.strftime("%Y-%m-%d"),
        "time": fetched.strftime("%H:%M:%S"),
        "bank": BANK_NAME,
        "currency": currency,
        "rate_type": RATE_TYPE,
        "bank_rate": float(rate),
        "market_rate": None,
        "markup_percent": None,
        "source_url": SOURCE_URL,
        "source_date": source_date,
        "source_time": source_time,
        "fetched_at": fetched.isoformat(),
        "status": determine_status(source_date),
    }


# ==========================================================
# MAIN AGENT
# ==========================================================

def collect():
    page = download_page()
    text = html_to_text(page)

    verify_rate_table(text)

    source_date = extract_source_date(text)
    source_time = extract_source_time(text)

    print("ICICI source date:", source_date)
    print("ICICI source time:", source_time)

    if not source_date:
        raise RuntimeError(
            "ICICI rate-card date could not be verified."
        )

    if determine_status(source_date) != "current":
        raise RuntimeError(
            "ICICI rate page is not current. "
            f"Source date: {source_date}"
        )

    records = []

    for currency in CURRENCIES:
        rate = extract_currency_rate(page, currency)

        if rate is None:
            continue

        record = build_record(
            currency,
            rate,
            source_date,
            source_time,
        )

        records.append(record)

        print(
            f"ICICI {currency}: {rate} "
            f"({record['status']})"
        )

    if not records:
        raise RuntimeError(
            "ICICI Agent returned no rates."
        )

    found = {
        record["currency"]
        for record in records
    }

    missing = set(CURRENCIES) - found

    if missing:
        raise RuntimeError(
            "ICICI Agent missing currencies: "
            + ", ".join(sorted(missing))
        )

    print()
    print("================================")
    print("ICICI AGENT COMPLETED")
    print("================================")
    print("Rate type:", RATE_TYPE)
    print("Rates captured:", len(records))

    return records


if __name__ == "__main__":
    collect()
