import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright


IST = ZoneInfo("Asia/Kolkata")
PAY_URL = "https://pay.flywire.com/"

ROOT_DIR = Path(__file__).resolve().parent.parent
DEBUG_DIR = ROOT_DIR / "data" / "flywire_debug"
DEBUG_DIR.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True)
class QuoteConfig:
    currency: str
    institution_country: str
    institution: str
    amount: int
    payment_country: str = "India"


QUOTE_AMOUNTS = [
    5000, 10000, 15000, 20000, 25000, 30000,
]

CURRENCY_ROUTES = {
    "USD": {"institution_country": "United States", "institution": "Harvard University"},
    "GBP": {"institution_country": "United Kingdom", "institution": "Imperial College"},
    "CAD": {"institution_country": "Canada", "institution": "Algoma University"},
    "EUR": {"institution_country": "Germany", "institution": "Constructor University Bremen gGmbH"},
    "AUD": {"institution_country": "Australia", "institution": "Melbourne Business School"},
    "NZD": {"institution_country": "New Zealand", "institution": "University of Waikato"},
    "SGD": {"institution_country": "Singapore", "institution": "Curtin Singapore"},
}

USD_AMOUNTS = QUOTE_AMOUNTS


def quote_config(currency, amount):
    route = CURRENCY_ROUTES[currency]
    return QuoteConfig(
        currency=currency,
        institution_country=route["institution_country"],
        institution=route["institution"],
        amount=amount,
    )


def usd_quote_config(amount):
    return quote_config("USD", amount)


USD_5000 = usd_quote_config(5000)


def now_ist():
    return datetime.now(IST)


def save_debug(page, prefix="flywire_failure"):
    stamp = now_ist().strftime("%Y%m%d_%H%M%S")

    screenshot = DEBUG_DIR / f"{prefix}_{stamp}.png"
    html_file = DEBUG_DIR / f"{prefix}_{stamp}.html"

    try:
        page.screenshot(
            path=str(screenshot),
            full_page=True,
        )
    except Exception:
        pass

    try:
        html_file.write_text(
            page.content(),
            encoding="utf-8",
        )
    except Exception:
        pass

    print("Debug screenshot:", screenshot)
    print("Debug HTML:", html_file)


def dismiss_privacy_popup(page):
    """
    Close Flywire/CookieYes privacy UI without opening the Opt Out dialog.
    """
    try:
        modal_close = page.locator(".cky-modal.cky-modal-open .cky-btn-close")
