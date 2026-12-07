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


# ==========================================================
# CONFIGURATION
# ==========================================================

@dataclass(frozen=True)
class QuoteConfig:
    currency: str
    institution_country: str
    institution: str
    amount: int
    payment_country: str = "India"


# How many times to try each quote (fresh browser each time) before
# recording it as failed.
QUOTE_ATTEMPTS = 2

QUOTE_AMOUNTS = [5000, 10000, 15000, 20000, 25000, 30000]
USD_AMOUNTS = QUOTE_AMOUNTS

CURRENCY_ROUTES = {
    "USD": {
        "institution_country": "United States",
        "institution": "Harvard University",
    },
    "GBP": {
        "institution_country": "United Kingdom",
        "institution": "Imperial College",
    },
    "CAD": {
        "institution_country": "Canada",
        "institution": "Algoma University",
    },
    "EUR": {
        "institution_country": "Germany",
        "institution": "Constructor University Bremen gGmbH",
    },
    "AUD": {
        "institution_country": "Australia",
        "institution": "Melbourne Business School",
    },
    "NZD": {
        "institution_country": "New Zealand",
        "institution": "University of Waikato",
    },
    "SGD": {
        "institution_country": "Singapore",
        "institution": "Curtin Singapore",
    },
}


def quote_config(currency, amount):
    if currency not in CURRENCY_ROUTES:
        raise ValueError(f"Unsupported currency: {currency}")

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


# ==========================================================
# GENERAL HELPERS
# ==========================================================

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

    # Save text from every frame as well.
    try:
        frame_text = []

        for index, frame in enumerate(page.frames):
            try:
                text = frame.locator("body").inner_text(timeout=5000)
                frame_text.append(
                    f"\n--- FRAME {index}: {frame.url} ---\n{text}"
                )
            except Exception as exc:
                frame_text.append(
                    f"\n--- FRAME {index}: {frame.url} ---\n"
                    f"Could not read frame: {exc}"
                )

        frame_file = DEBUG_DIR / f"{prefix}_{stamp}_frames.txt"
        frame_file.write_text(
            "\n".join(frame_text),
            encoding="utf-8",
        )

        print("Debug frame text:", frame_file)

    except Exception:
        pass

    print("Debug screenshot:", screenshot)
    print("Debug HTML:", html_file)


def dismiss_privacy_popup(page):
    try:
        modal_close = page.locator(
            ".cky-modal.cky-modal-open .cky-btn-close"
        )

        if modal_close.count() and modal_close.first.is_visible():
            modal_close.first.click(timeout=3000)
            page.wait_for_timeout(400)
            print("Privacy preferences modal closed.")

    except Exception:
        pass

    try:
        banner_close = page.locator(
            ".cky-consent-container .cky-banner-btn-close"
        )

        if banner_close.count() and banner_close.first.is_visible():
            banner_close.first.click(timeout=3000)
            page.wait_for_timeout(400)
            print("Privacy banner closed.")

    except Exception:
        pass


def click_visible_exact_text(page, text, timeout=10000):
    locator = page.get_by_text(
        re.compile(
            rf"^\s*{re.escape(text)}\s*$",
            re.I,
        )
    )

    for i in range(locator.count()):
        item = locator.nth(i)

        try:
            if not item.is_visible():
                continue

            tag = item.evaluate(
                "el => el.tagName.toLowerCase()"
            )

            if tag == "input":
                continue

            item.click(timeout=timeout)
            return True

        except Exception:
            continue

    try:
        options = page.get_by_role(
            "option",
            name=re.compile(
                rf"^\s*{re.escape(text)}\s*$",
                re.I,
            ),
        )

        for i in range(options.count()):
            option = options.nth(i)

            if option.is_visible():
                option.click(timeout=timeout)
                return True

    except Exception:
        pass

    return False


# ==========================================================
# INSTITUTION COUNTRY SELECTION
# ==========================================================

def choose_country(page, country):
    print("Selecting institution country:", country)

    country_select = page.locator("#countryDropdown")
    country_select.wait_for(state="attached", timeout=20000)

    visible_control = page.locator(
        "#countryDropdown + .select2 .select2-selection"
    )

    if visible_control.count() == 0:
        visible_control = page.locator(
            "[aria-labelledby='select2-countryDropdown-container']"
        )

    visible_control.first.wait_for(
        state="visible",
        timeout=15000,
    )

    visible_control.first.click()

    search = page.locator(
        ".select2-container--open input.select2-search__field"
    )

    search.wait_for(state="visible", timeout=10000)
    search.fill(country)

    print("Country search entered:", country)
    page.wait_for_timeout(700)

    results = page.locator(
        ".select2-container--open .select2-results__option"
    )

    results.first.wait_for(state="visible", timeout=15000)

    matching = results.filter(has_text=country)

    if matching.count() == 0:
        available = []

        for i in range(min(results.count(), 10)):
            try:
                text = results.nth(i).inner_text().strip()

                if text:
                    available.append(text)

            except Exception:
                pass

        raise RuntimeError(
            f'Country result "{country}" was not found. '
            f"Visible results: {available}"
        )

    chosen = matching.first

    print("Country result found:", chosen.inner_text().strip())

    chosen.click(timeout=10000)
    page.wait_for_timeout(1000)

    selected_country = page.locator(
        "#select2-countryDropdown-container"
    ).inner_text().strip()

    selected_value = country_select.input_value()

    print(
        "Institution country selected:",
        selected_country,
        f"({selected_value})",
    )

    if country.lower() not in selected_country.lower():
        raise RuntimeError(
            f'Country selection verification failed. '
            f'Expected "{country}", got "{selected_country}".'
        )

    try:
        page.wait_for_function(
            """
            () => {
                const el = document.querySelector('#institutionDropdown');
                return el && !el.disabled;
            }
            """,
            timeout=20000,
        )

    except Exception:
        disabled = page.locator(
            "#institutionDropdown"
        ).is_disabled()

        section_class = page.locator(
            "[data-testid='institution-section-dropdown']"
        ).get_attribute("class")

        raise RuntimeError(
            "Country was selected, but Flywire did not enable "
            f"the institution selector. disabled={disabled}; "
            f"section_class={section_class}"
        )

    print("Institution selector enabled.")


# ==========================================================
# INSTITUTION SELECTION
# ==========================================================

def choose_institution(page, institution):
    print("Selecting institution:", institution)

    institution_select = page.locator("#institutionDropdown")
    institution_select.wait_for(state="attached", timeout=20000)

    page.wait_for_function(
        """
        () => {
            const el = document.querySelector('#institutionDropdown');
            return el && !el.disabled;
        }
        """,
        timeout=20000,
    )

    visible_control = page.locator(
        "#institutionDropdown + .select2 .select2-selection"
    )

    if visible_control.count() == 0:
        visible_control = page.locator(
            "[aria-labelledby='select2-institutionDropdown-container']"
        )

    visible_control.first.wait_for(
        state="visible",
        timeout=15000,
    )

    visible_control.first.click()

    search = page.locator(
        ".select2-container--open input.select2-search__field"
    )

    search.wait_for(state="visible", timeout=15000)
    search.fill(institution)

    print("Institution search entered:", institution)
    page.wait_for_timeout(1500)

    results = page.locator(
        ".select2-container--open .select2-results__option"
    )

    results.first.wait_for(state="visible", timeout=20000)

    matching = results.filter(has_text=institution)

    if matching.count() == 0:
        available = []

        for i in range(min(results.count(), 10)):
            try:
                text = results.nth(i).inner_text().strip()

                if text:
                    available.append(text)

            except Exception:
                pass

        raise RuntimeError(
            f'Institution result "{institution}" was not found. '
            f"Visible results: {available}"
        )

    chosen = matching.first
    chosen_text = chosen.inner_text().strip()

    print("Institution result found:", chosen_text)

    chosen.click(timeout=15000)
    page.wait_for_timeout(1000)

    selected_text = ""

    try:
        selected_text = page.locator(
            "#select2-institutionDropdown-container"
        ).inner_text().strip()

    except Exception:
        pass

    selected_value = institution_select.input_value()

    print("Institution selected:", selected_text or selected_value)

    if not selected_value:
        raise RuntimeError(
            f'Flywire did not retain the institution selection for '
            f'"{institution}".'
        )


# ==========================================================
# BUTTON HELPERS
# ==========================================================

def click_action(page, text, timeout=15000):
    try:
        buttons = page.get_by_role(
            "button",
            name=re.compile(
                rf"^\s*{re.escape(text)}\s*$",
                re.I,
            ),
        )

        for i in range(buttons.count()):
            button = buttons.nth(i)

            if button.is_visible():
                button.click(timeout=timeout)
                return

    except Exception:
        pass

    if click_visible_exact_text(
        page,
        text,
        timeout=timeout,
    ):
        return

    raise RuntimeError(f'Could not click "{text}".')


# ==========================================================
# AMOUNT INPUT
# ==========================================================

def get_editable_inputs(page):
    selector = (
        "input:not([type='checkbox'])"
        ":not([type='radio'])"
        ":not([type='hidden'])"
        ":not([type='submit'])"
        ":not([type='button'])"
    )

    locator = page.locator(selector)
    result = []

    for i in range(locator.count()):
        field = locator.nth(i)

        try:
            if field.is_visible() and field.is_enabled():
                result.append(field)

        except Exception:
            continue

    return result


def fill_destination_amount(page, amount):
    print("Entering destination amount:", amount)

    try:
        labelled = page.get_by_label(
            re.compile(r"Amount", re.I)
        )

        for i in range(labelled.count()):
            field = labelled.nth(i)

            if field.is_visible() and field.is_enabled():
                tag = field.evaluate(
                    "el => el.tagName.toLowerCase()"
                )

                if tag == "input":
                    field.fill(str(amount))
                    print("Destination amount entered.")
                    return

    except Exception:
        pass

    for field in get_editable_inputs(page):
        try:
            metadata = " ".join(
                [
                    field.get_attribute("placeholder") or "",
                    field.get_attribute("aria-label") or "",
                    field.get_attribute("name") or "",
                    field.get_attribute("id") or "",
                ]
            )

            if re.search(r"amount|receiv", metadata, re.I):
                field.fill(str(amount))
                print("Destination amount entered.")
                return

        except Exception:
            continue

    try:
        receives = page.get_by_text(
            re.compile(r"receives", re.I)
        )

        for i in range(receives.count()):
            label = receives.nth(i)

            if not label.is_visible():
                continue

            parent = label.locator("xpath=..")

            for _ in range(6):
                inputs = parent.locator(
                    "input:not([type='checkbox'])"
                    ":not([type='radio'])"
                    ":not([type='hidden'])"
                )

                for j in range(inputs.count()):
                    field = inputs.nth(j)

                    if field.is_visible() and field.is_enabled():
                        field.fill(str(amount))
                        print("Destination amount entered.")
                        return

                parent = parent.locator("xpath=..")

    except Exception:
        pass

    raise RuntimeError(
        "Could not locate the destination amount field."
    )


# ==========================================================
# PAYMENT ORIGIN
# ==========================================================

def choose_payment_country(page, country):
    print("Selecting payment origin:", country)

    candidates = []

    try:
        loc = page.get_by_placeholder(
            re.compile(r"country|region", re.I)
        )

        for i in range(loc.count()):
            candidates.append(loc.nth(i))

    except Exception:
        pass

    try:
        loc = page.get_by_label(
            re.compile(r"country|region|payment.*from", re.I)
        )

        for i in range(loc.count()):
            candidates.append(loc.nth(i))

    except Exception:
        pass

    for field in candidates:
        try:
            if not field.is_visible() or not field.is_enabled():
                continue

            tag = field.evaluate(
                "el => el.tagName.toLowerCase()"
            )

            if tag == "select":
                try:
                    field.select_option(label=country)

                except Exception:
                    field.select_option(value=country)

                print("Payment origin selected:", country)
                return

            if tag == "input":
                field.click()
                field.fill(country)
                page.wait_for_timeout(900)

                if click_visible_exact_text(page, country):
                    print("Payment origin selected:", country)
                    return

        except Exception:
            continue

    for field in get_editable_inputs(page):
        try:
            metadata = " ".join(
                [
                    field.get_attribute("placeholder") or "",
                    field.get_attribute("aria-label") or "",
                    field.get_attribute("name") or "",
                ]
            )

            if not re.search(r"country|region", metadata, re.I):
                continue

            field.click()
            field.fill(country)
            page.wait_for_timeout(900)

            if click_visible_exact_text(page, country):
                print("Payment origin selected:", country)
                return

        except Exception:
            continue

    raise RuntimeError(
        f'Could not select payment origin "{country}".'
    )


# ==========================================================
# INR QUOTE EXTRACTION
# ==========================================================

# Currency markers Flywire has been seen to render: the Indian rupee sign
# (U+20B9), the older RUPEE SIGN (U+20A8) -- which is what the live
# payment-method page actually shows -- plus "Rs"/"Rs."/"INR" text.
INR_AMOUNT_PATTERN = re.compile(
    r"(?:[₹₨]\s*|Rs\.?\s*|INR\s*)"
    r"([\d][\d,]*(?:\.\d{1,2})?)",
    re.IGNORECASE,
)

# Boundary markers that indicate the text window has moved on to a
# different payment method / unrelated section. Used to stop the
# scoped search (and the window it hands to parse_inr) from wandering
# into a different payment method's amount.
_NEXT_BOUNDARY_PATTERN = re.compile(
    r"Select\b|Offline\s+bank\s+transfer|Wire\s+transfer|"
    r"Debit\s+card|Credit\s+card|UPI|Net\s*banking",
    re.IGNORECASE,
)


def normalise_text(text):
    # Collapse every variant of "invisible" Unicode whitespace that
    # Flywire (or the browser's text rendering) can emit around a
    # currency amount, so the regex only ever sees plain ASCII spaces.
    for char in (
        "\u00a0",  # non-breaking space
        "\u202f",  # narrow non-breaking space
        "\u2009",  # thin space
        "\u2007",  # figure space
        "\u2060",  # word joiner
        "\ufeff",  # BOM / zero-width no-break space
    ):
        text = text.replace(char, " ")
    return text


def parse_inr(text):
    """
    Parse an INR amount out of an already-scoped snippet of text
    (e.g. the text immediately following the Offline bank transfer
    label). Never returns an empty value and never calls float("") --
    any unparsable input raises a descriptive RuntimeError instead.
    """

    if text is None:
        raise RuntimeError("Could not find INR quote in text: None")

    text = normalise_text(text)

    match = INR_AMOUNT_PATTERN.search(text)

    if not match:
        raise RuntimeError(
            "Could not find INR quote in text: "
            + repr(text[:500])
        )

    raw_value = match.group(1).replace(",", "").strip()

    if not raw_value:
        raise RuntimeError(
            "INR quote pattern matched but captured an empty value "
            "in text: " + repr(text[:500])
        )

    value = float(raw_value)

    if value <= 0:
        raise RuntimeError(
            f"Extracted INR quote was not positive: {value} "
            "(text: " + repr(text[:500]) + ")"
        )

    return value


def extract_offline_quote(page):
    print("Looking for Offline bank transfer quote...")

    # Flywire may display the payment method inside a third-party
    # iframe. page.locator("body").inner_text() does not reliably
    # include the text inside cross-origin frames.
    #
    # Therefore, inspect the main page and every available frame.

    page.wait_for_timeout(2000)

    frame_texts = []

    for index, frame in enumerate(page.frames):
        try:
            frame_body = frame.locator("body")

            text = frame_body.inner_text(timeout=7000)
            text = normalise_text(text)

            if text.strip():
                frame_texts.append(
                    {
                        "index": index,
                        "url": frame.url,
                        "text": text,
                    }
                )

                print(
                    f"Read frame {index}: "
                    f"{frame.url[:150]}"
                )

        except Exception as exc:
            print(
                f"Could not read frame {index}: {exc}"
            )

    if not frame_texts:
        raise RuntimeError(
            "Could not read visible text from the page or its frames."
        )

    # Find the INR amount belonging specifically to the Offline bank
    # transfer card. "Offline bank transfer" can appear more than once
    # in the page (e.g. a section heading as well as the actual card),
    # so every occurrence in every frame is tried, not just the first.
    #
    # Each occurrence's search window is cut off at whichever comes
    # first: the next payment-method boundary (another method name,
    # or the "Select" button that terminates this card), or a hard
    # 2000-character cap as a last-resort safety net. There is no
    # unscoped fallback -- if no occurrence yields a parseable amount
    # within its own scoped window, this raises rather than guessing
    # at an unrelated number elsewhere on the page.
    for item in frame_texts:
        text = item["text"]

        for position in re.finditer(
            r"Offline\s+bank\s+transfer",
            text,
            re.IGNORECASE,
        ):
            window_end = min(
                position.end() + 2000,
                len(text),
            )

            boundary = _NEXT_BOUNDARY_PATTERN.search(
                text,
                position.end(),
            )

            if boundary:
                window_end = min(window_end, boundary.end())

            nearby = text[position.end():window_end]

            print(
                f"Offline bank transfer found in frame "
                f"{item['index']} at offset {position.start()}."
            )

            print("Scoped text after payment method:")
            print(repr(nearby[:700]))

            try:
                quote = parse_inr(nearby)

            except RuntimeError as exc:
                print(
                    f"Could not parse an INR amount in this scoped "
                    f"window (frame {item['index']}, "
                    f"offset {position.start()}): {exc}"
                )
                continue

            print(
                f"INR quote extracted from frame "
                f"{item['index']}: {quote:,.2f}"
            )

            return quote

    # Final diagnostic output.
    print("No INR quote found in any readable frame.")

    for item in frame_texts:
        print()
        print(
            f"----- FRAME {item['index']} "
            f"VISIBLE TEXT -----"
        )
        print(item["text"][:2500])

    raise RuntimeError(
        "INR quote was not found in the main page or its iframes. "
        "Check the saved frame text debug file."
    )


# ==========================================================
# MAIN QUOTE COLLECTION
# ==========================================================

def collect_quote(config=USD_5000, headless=True):

    print()
    print("================================")
    print("FLYWIRE QUOTE AGENT")
    print("================================")

    print("Institution country:", config.institution_country)
    print("Institution:", config.institution)
    print("Destination currency:", config.currency)
    print("Destination amount:", config.amount)
    print("Payment origin:", config.payment_country)

    print(
        "Route: Full Loan Financing -> "
        "Bank -> SBI -> Offline bank transfer"
    )

    timestamp = now_ist()

    with sync_playwright() as p:

        browser = p.chromium.launch(
            headless=headless,
            args=[
                "--disable-dev-shm-usage",
                "--no-sandbox",
            ],
        )

        context = browser.new_context(
            locale="en-US",
            timezone_id="Asia/Kolkata",
            viewport={
                "width": 1440,
                "height": 1100,
            },
        )

        page = context.new_page()
        page.set_default_timeout(15000)

        try:
            print("Opening:", PAY_URL)

            page.goto(
                PAY_URL,
                wait_until="domcontentloaded",
                timeout=90000,
            )

            page.wait_for_timeout(3000)

            page.get_by_text(
                re.compile(r"MAKE A PAYMENT", re.I)
            ).first.wait_for(
                state="visible",
                timeout=30000,
            )

            dismiss_privacy_popup(page)

            # PAGE 1: COUNTRY AND INSTITUTION

            choose_country(
                page,
                config.institution_country,
            )

            choose_institution(
                page,
                config.institution,
            )

            try:
                page.screenshot(
                    path=str(
                        DEBUG_DIR
                        / f"checkpoint_{config.currency}_selected.png"
                    ),
                    full_page=True,
                )
            except Exception:
                pass

            print("Country + institution completed successfully.")

            click_action(page, "Continue")
            page.wait_for_timeout(2500)

            # PAGE 2: AMOUNT AND PAYMENT ORIGIN

            fill_destination_amount(
                page,
                config.amount,
            )

            choose_payment_country(
                page,
                config.payment_country,
            )

            print("Clicking payment Next...")

            clicked_next = False
            last_next_error = None

            for attempt in range(1, 5):
                try:
                    page.wait_for_timeout(1000)

                    btn = page.locator(
                        'button[data-testid="next"]:visible'
                    ).first

                    btn.wait_for(
                        state="visible",
                        timeout=15000,
                    )

                    btn.click(timeout=30000)

                    clicked_next = True

                    print(
                        f"Payment Next clicked (attempt {attempt})."
                    )
                    break

                except Exception as exc:
                    last_next_error = exc

                    print(
                        f"Payment Next attempt {attempt} "
                        "did not complete; retrying..."
                    )

            if not clicked_next:
                raise RuntimeError(
                    "Could not click Flywire payment Next "
                    f"after 4 attempts. Last error: {last_next_error}"
                )

            page.get_by_text(
                "What is the source of funds for this payment?",
                exact=False,
            ).first.wait_for(
                state="visible",
                timeout=30000,
            )

            print("Source of funds page loaded.")

            # SOURCE OF FUNDS

            print("Selecting Full Loan Financing...")

            source_card = page.locator(
                '[data-testid="desktop-sourceOfFunds-education_loan"]'
            )

            source_card.wait_for(
                state="visible",
                timeout=15000,
            )

            source_card.get_by_role(
                "button",
                name="Select",
                exact=True,
            ).click()

            page.get_by_text(
                "Select your loan provider",
                exact=False,
            ).first.wait_for(
                state="visible",
                timeout=20000,
            )

            print("Full Loan Financing selected.")
            print("Loan provider page loaded.")

            # LOAN PROVIDER TYPE

            print("Selecting Bank...")

            bank_card = page.locator(
                '[data-testid="loanProviderCategory-banks"]'
            )

            bank_card.wait_for(
                state="visible",
                timeout=15000,
            )

            bank_card.click(timeout=10000)

            page.get_by_text(
                "I have taken a loan from SBI",
                exact=False,
            ).first.wait_for(
                state="visible",
                timeout=20000,
            )

            print("Bank selected.")

            # SBI

            print("Selecting SBI loan...")

            sbi_text = page.get_by_text(
                "I have taken a loan from SBI",
                exact=False,
            ).first

            sbi_text.wait_for(
                state="visible",
                timeout=15000,
            )

            try:
                sbi_text.click(timeout=5000)

            except Exception:
                sbi_card = sbi_text.locator(
                    "xpath=ancestor::*[.//button[normalize-space()='Continue']][1]"
                )

                sbi_card.get_by_role(
                    "button",
                    name="Continue",
                    exact=True,
                ).click()

            page.wait_for_timeout(500)

            continue_buttons = page.get_by_role(
                "button",
                name="Continue",
                exact=True,
            )

            for i in range(continue_buttons.count()):
                btn = continue_buttons.nth(i)

                try:
                    if btn.is_visible() and btn.is_enabled():
                        btn.click(timeout=5000)
                        break

                except Exception:
                    pass

            print("SBI loan provider selected.")

            page.wait_for_timeout(3000)

            # QUOTE EXTRACTION

            inr_quote = extract_offline_quote(page)

            effective_rate = round(
                inr_quote / config.amount,
                4,
            )

            record = {
                "timestamp": timestamp.isoformat(),
                "currency": config.currency,
                "amount": config.amount,
                "inr_quote": inr_quote,
                "effective_rate": effective_rate,
                "institution_country": config.institution_country,
                "institution": config.institution,
                "payment_country": config.payment_country,
                "funding_type": "Full Loan Financing",
                "loan_provider_type": "Bank",
                "loan_provider": "SBI",
                "payment_method": "Offline bank transfer",
                "source_url": PAY_URL,
                "status": "current",
            }

            print()
            print("================================")
            print("FLYWIRE QUOTE CAPTURED")
            print("================================")

            print("Currency:", config.currency)
            print("Amount:", config.amount)
            print("INR Quote:", inr_quote)
            print("Effective Rate:", effective_rate)
            print("Timestamp:", timestamp.isoformat())

            return record

        except Exception as exc:
            print()
            print("FLYWIRE AGENT FAILED:")
            print(str(exc))

            save_debug(
                page,
                prefix=(
                    f"flywire_{config.currency}_"
                    f"{config.amount}_failure"
                ),
            )

            raise

        finally:
            context.close()
            browser.close()


# ==========================================================
# BACKWARD-COMPATIBLE USD FUNCTIONS
# ==========================================================

def collect_usd_5000(headless=True):
    return collect_quote(
        USD_5000,
        headless=headless,
    )


def collect_usd_denominations(headless=True, amounts=None):
    if amounts is None:
        amounts = USD_AMOUNTS

    records = []

    for amount in amounts:
        config = usd_quote_config(amount)

        record = collect_quote(
            config,
            headless=headless,
        )

        records.append(record)

    return records


# ==========================================================
# MULTI-CURRENCY CONTROLLER FUNCTION
# ==========================================================

def collect_currency_denominations(
    currency,
    headless=True,
    amounts=None,
):
    """
    Controller-compatible function.

    Called by the controller as:
        collect_currency_denominations(currency, headless=True)

    Collects all configured denominations for one currency.
    """

    if currency not in CURRENCY_ROUTES:
        raise ValueError(
            f"Unsupported currency: {currency}"
        )

    if amounts is None:
        amounts = QUOTE_AMOUNTS

    records = []

    route = CURRENCY_ROUTES[currency]

    print()
    print("================================")
    print(f"FLYWIRE {currency} QUOTE RUN")
    print("================================")

    print(
        "Institution country:",
        route["institution_country"],
    )

    print(
        "Institution:",
        route["institution"],
    )

    print("Amounts:", amounts)

    failures = []

    for index, amount in enumerate(amounts, start=1):

        print()
        print("################################")
        print(
            f"{currency} QUOTE {index}/{len(amounts)}: "
            f"{currency} {amount:,}"
        )
        print("################################")

        config = quote_config(
            currency,
            amount,
        )

        record = None
        last_error = None

        # Flywire's UI occasionally flakes (e.g. the institution dropdown
        # not enabling after the country is picked). Each attempt uses a
        # fresh browser, so one retry clears the transient cases without
        # ever fabricating a value.
        for attempt in range(1, QUOTE_ATTEMPTS + 1):
            try:
                record = collect_quote(
                    config,
                    headless=headless,
                )
                break

            except Exception as exc:
                last_error = exc
                print(
                    f"Attempt {attempt}/{QUOTE_ATTEMPTS} failed for "
                    f"{currency} {amount:,}: {exc}"
                )

        if record is None:
            exc = last_error
            # A single bad denomination must not take down the
            # whole currency run, and must never silently fabricate
            # a result: the failure is recorded, the already-collected
            # records for this currency are preserved, and collection
            # continues with the next denomination.
            print(
                f"FAILED {currency} {amount:,}: {exc}"
            )

            failures.append(
                {
                    "currency": currency,
                    "amount": amount,
                    "error": str(exc),
                }
            )

            continue

        records.append(record)

        print(
            f"Captured {currency} {amount:,} -> "
            f"INR {record['inr_quote']:,.2f} -> "
            f"Rate {record['effective_rate']}"
        )

    print()
    print(
        f"{currency} completed: {len(records)}/{len(amounts)} quotes "
        f"({len(failures)} failed)"
    )

    for failure in failures:
        print(
            f"  FAILED {failure['currency']} "
            f"{failure['amount']:,}: {failure['error']}"
        )

    return records


# ==========================================================
# SCRIPT ENTRY POINT
# ==========================================================

if __name__ == "__main__":
    for currency in CURRENCY_ROUTES:
        collect_currency_denominations(currency)
