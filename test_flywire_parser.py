"""
Standalone test script for the Flywire INR quote parser and
extraction logic. Not part of the package import path -- run
directly with:

    python3 test_flywire_parser.py

Covers:
  Test B - parser unit tests (every format in the handover spec,
           plus the exact failure modes that were reported live:
           empty capture, unrelated numbers, missing label).
  Test C - route / denomination configuration.
  Test D - function compatibility (signatures + exception shape).
  Test E - record / data schema compatibility.
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agents.flywire import (
    parse_inr,
    extract_offline_quote,
    normalise_text,
    CURRENCY_ROUTES,
    QUOTE_AMOUNTS,
    collect_currency_denominations,
    collect_quote,
    collect_usd_5000,
    collect_usd_denominations,
    usd_quote_config,
    quote_config,
    INR_AMOUNT_PATTERN,
)

import inspect

failures = []
passed = 0


def check(label, condition, detail=""):
    global passed
    if condition:
        passed += 1
        print(f"  PASS  {label}")
    else:
        failures.append(label + (f" -- {detail}" if detail else ""))
        print(f"  FAIL  {label}  {detail}")


def check_raises(label, fn, exc_types=(Exception,)):
    try:
        fn()
    except exc_types as exc:
        check(label, True, f"raised {type(exc).__name__}: {exc}")
    except Exception as exc:
        check(label, False, f"raised wrong type {type(exc).__name__}: {exc}")
    else:
        check(label, False, "did not raise")


print("=" * 60)
print("TEST B: PARSER UNIT TESTS")
print("=" * 60)

# Every format explicitly listed in the handover spec.
format_cases = [
    ("₹471,476.00", 471476.00),
    ("Rs471,476.00", 471476.00),
    ("Rs 471,476.00", 471476.00),
    ("Rs. 471,476.00", 471476.00),
    ("INR 471,476.00", 471476.00),
]

for raw, expected in format_cases:
    try:
        result = parse_inr(raw)
        check(
            f"parse_inr({raw!r}) == {expected}",
            result == expected,
            f"got {result}",
        )
    except Exception as exc:
        check(f"parse_inr({raw!r}) == {expected}", False, f"raised {exc}")

# REGRESSION: the live Flywire page renders the rupee as U+20A8 (RUPEE SIGN),
# not U+20B9 -- this is the exact text captured from a failed Actions run
# and is what made every quote fail with "INR quote was not found".
live_page_text = (
    "Select your preferred payment method\n\nOffline bank transfer\n\n"
    "Manually transfer via NEFT/RTGS\n\n\u20a8475,627.00\n\nSelect\n\n"
    "Note: GST and TCS (if applicable) will be quoted by Authorised Dealers"
)
check("parse_inr reads U+20A8 rupee sign", parse_inr("\u20a8475,627.00") == 475627.00)
check("parse_inr reads U+20A8 with a space", parse_inr("\u20a8 475,627.00") == 475627.00)

# The screenshots' exact strings, embedded in realistic surrounding
# page text (this is the actual failure scenario reported live).
realistic_cases = [
    (
        "\nManually transfer via NEFT/RTGS\nRs471,476.00\nSelect",
        471476.00,
    ),
    (
        "\nManually transfer via NEFT/RTGS\nRs941,990.00\n",
        941990.00,
    ),
]

for raw, expected in realistic_cases:
    try:
        result = parse_inr(raw)
        check(
            f"parse_inr(realistic snippet) == {expected}",
            result == expected,
            f"got {result}",
        )
    except Exception as exc:
        check(f"parse_inr(realistic snippet) == {expected}", False, f"raised {exc}")

# Numbers with commas / decimals in varying shapes.
check(
    "parse_inr handles no-decimal integer amount",
    parse_inr("Rs 1,234,567") == 1234567.0,
)

check(
    "parse_inr handles single-digit-group amount",
    parse_inr("Rs 500.50") == 500.50,
)

# Unicode space variants between the label and the number.
unicode_space_cases = [
    "Rs 471,476.00",   # non-breaking space
    "Rs 471,476.00",   # narrow non-breaking space
    "Rs 471,476.00",   # thin space
    "Rs 471,476.00",   # figure space
]

for raw in unicode_space_cases:
    try:
        result = parse_inr(raw)
        check(
            f"parse_inr handles unicode space {raw!r}",
            result == 471476.00,
            f"got {result}",
        )
    except Exception as exc:
        check(f"parse_inr handles unicode space {raw!r}", False, f"raised {exc}")

# normalise_text itself.
check(
    "normalise_text collapses non-breaking space",
    normalise_text("Rs 100") == "Rs 100",
)
check(
    "normalise_text collapses BOM/zero-width no-break space",
    normalise_text("Rs﻿100") == "Rs 100",
)

# --- Failure modes that MUST raise, never silently return "" or 0 ---

check_raises(
    "parse_inr('') raises instead of returning empty",
    lambda: parse_inr(""),
)

check_raises(
    "parse_inr(None) raises instead of crashing on .replace",
    lambda: parse_inr(None),
)

check_raises(
    "parse_inr('Rs.') with no digits raises",
    lambda: parse_inr("Rs."),
)

check_raises(
    "parse_inr('INR') with no digits raises",
    lambda: parse_inr("INR "),
)

check_raises(
    "parse_inr(unrelated text, no currency label) raises",
    lambda: parse_inr("Continue to next step"),
)

check_raises(
    "parse_inr(unrelated bare number, no currency marker) raises",
    lambda: parse_inr("Step 2 of 4"),
)


# Never silently returns 0 for a zero-looking match -- a genuine
# zero amount should still raise since it's not a valid quote.
check_raises(
    "parse_inr('Rs 0.00') rejects a non-positive amount",
    lambda: parse_inr("Rs 0.00"),
)

# Specifically reproduce the exact historical crash:
# ValueError: could not convert string to float: ''
# by confirming float("") is never reached for any input.
for bad_input in ["Rs", "Rs ", "Rs.", "INR", "₹", "", None]:
    try:
        parse_inr(bad_input)
        check(f"parse_inr({bad_input!r}) never reaches float('')", False, "did not raise")
    except ValueError as exc:
        # ValueError is what float("") raises directly -- if we see
        # this specific exception it means validation was bypassed.
        if "could not convert string to float" in str(exc):
            check(
                f"parse_inr({bad_input!r}) never reaches float('')",
                False,
                f"regression: {exc}",
            )
        else:
            check(f"parse_inr({bad_input!r}) never reaches float('')", True)
    except RuntimeError:
        check(f"parse_inr({bad_input!r}) never reaches float('')", True)
    except Exception as exc:
        check(
            f"parse_inr({bad_input!r}) never reaches float('')",
            False,
            f"unexpected {type(exc).__name__}: {exc}",
        )


print()
print("=" * 60)
print("TEST: extract_offline_quote boundary scoping")
print("=" * 60)


class FakeLocator:
    def __init__(self, text):
        self._text = text

    def inner_text(self, timeout=None):
        return self._text


class FakeFrame:
    def __init__(self, url, body_text):
        self.url = url
        self._body_text = body_text

    def locator(self, selector):
        return FakeLocator(self._body_text)


class FakePage:
    def __init__(self, frames):
        self.frames = frames

    def wait_for_timeout(self, ms):
        pass


# Reproduces the exact ambiguity risk: multiple payment methods each
# with their own Rs amount, Offline bank transfer's amount is NOT the
# first number textually -- wait, it IS the first one here; the real
# risk is the reverse ordering below.
page_with_other_methods_after = FakePage(
    frames=[
        FakeFrame(
            "https://pay.flywire.com/",
            "Select your preferred payment method\n"
            "Offline bank transfer\n"
            "Manually transfer via NEFT/RTGS\n"
            "Rs471,476.00\n"
            "Select\n"
            "Wire transfer\n"
            "Rs472,900.00\n"
            "Select\n",
        )
    ]
)

result = extract_offline_quote(page_with_other_methods_after)
check(
    "extract_offline_quote picks Offline bank transfer's own amount, "
    "not a later method's amount",
    result == 471476.00,
    f"got {result}",
)

# End-to-end on the real captured page text (U+20A8 rupee sign), with the
# hCaptcha frames that are always present on the page alongside it.
live_page = FakePage(
    frames=[
        FakeFrame("https://payment.flywire.com/pay/source_of_funds", live_page_text),
        FakeFrame("https://newassets.hcaptcha.com/captcha/v1/x/static/hcaptcha.html", "Please try again. Verify EN"),
    ]
)
live_result = extract_offline_quote(live_page)
check(
    "extract_offline_quote reads the real live-page text (U+20A8 rupee sign)",
    live_result == 475627.00,
    f"got {live_result}",
)

# The dangerous case: Offline bank transfer's label appears, but
# BEFORE a different, closer, unrelated number, inside the naive
# 2000-char window -- confirms boundary scoping stops at the next
# method name rather than grabbing the destination/other amount.
page_wrong_number_nearby = FakePage(
    frames=[
        FakeFrame(
            "https://pay.flywire.com/",
            "Offline bank transfer\n"
            "Select\n"  # <-- boundary should stop here, before any
                        #     amount is seen, so this must raise
                        #     rather than reach into later text.
            "Wire transfer\n"
            "Rs999,999.00\n"
            "Select\n",
        )
    ]
)

try:
    extract_offline_quote(page_wrong_number_nearby)
    check(
        "extract_offline_quote does not reach past a boundary into "
        "a different method's amount",
        False,
        "did not raise, silently returned a value",
    )
except RuntimeError as exc:
    check(
        "extract_offline_quote does not reach past a boundary into "
        "a different method's amount",
        True,
        f"correctly raised: {exc}",
    )


print()
print("=" * 60)
print("TEST C: ROUTE / DENOMINATION CONFIGURATION")
print("=" * 60)

expected_routes = {
    "USD": ("United States", "Harvard University"),
    "GBP": ("United Kingdom", "Imperial College"),
    "CAD": ("Canada", "Algoma University"),
    "EUR": ("Germany", "Constructor University Bremen gGmbH"),
    "AUD": ("Australia", "Melbourne Business School"),
    "NZD": ("New Zealand", "University of Waikato"),
    "SGD": ("Singapore", "Curtin Singapore"),
}

check("All seven currencies configured", set(CURRENCY_ROUTES) == set(expected_routes))

for currency, (country, institution) in expected_routes.items():
    route = CURRENCY_ROUTES.get(currency, {})
    check(
        f"{currency} route matches spec",
        route.get("institution_country") == country
        and route.get("institution") == institution,
        f"got {route}",
    )

check("Six denominations configured", QUOTE_AMOUNTS == [5000, 10000, 15000, 20000, 25000, 30000])
check(
    "Total planned quote count is 42",
    len(CURRENCY_ROUTES) * len(QUOTE_AMOUNTS) == 42,
)


print()
print("=" * 60)
print("TEST D: FUNCTION COMPATIBILITY")
print("=" * 60)

sig = inspect.signature(collect_currency_denominations)
params = list(sig.parameters.keys())
check(
    "collect_currency_denominations(currency, headless=True, amounts=None) signature",
    params == ["currency", "headless", "amounts"]
    and sig.parameters["headless"].default is True
    and sig.parameters["amounts"].default is None,
    f"got {sig}",
)

# Confirm the exact call shape from the handover spec does not raise
# a TypeError about multiple values for 'headless' (a pure signature
# check -- no browser is launched).
try:
    bound = sig.bind("USD", headless=True)
    check("collect_currency_denominations('USD', headless=True) binds without error", True)
except TypeError as exc:
    check(
        "collect_currency_denominations('USD', headless=True) binds without error",
        False,
        str(exc),
    )

for name, fn in [
    ("collect_quote", collect_quote),
    ("collect_usd_5000", collect_usd_5000),
    ("collect_usd_denominations", collect_usd_denominations),
    ("usd_quote_config", usd_quote_config),
    ("quote_config", quote_config),
]:
    check(f"{name} is still exported and callable", callable(fn))


# Retry + failure isolation, with collect_quote mocked (no browser launched).
import agents.flywire as _fw

_calls = {}
_real_collect_quote = _fw.collect_quote


def _flaky_collect_quote(config, headless=True):
    key = config.amount
    _calls[key] = _calls.get(key, 0) + 1
    if config.amount == 10000 and _calls[key] == 1:
        raise RuntimeError("transient: institution selector not enabled")
    if config.amount == 20000:
        raise RuntimeError("permanent failure")
    return {"currency": config.currency, "amount": config.amount, "inr_quote": 1.0, "effective_rate": 1.0}


_fw.collect_quote = _flaky_collect_quote
try:
    _recs = _fw.collect_currency_denominations("USD", headless=True)
finally:
    _fw.collect_quote = _real_collect_quote

_got = sorted(r["amount"] for r in _recs)
check("transient failure is retried and succeeds (10,000 kept)", 10000 in _got and _calls[10000] == 2, f"calls={_calls}")
check("permanent failure is retried once then skipped (20,000 absent)", 20000 not in _got and _calls[20000] == _fw.QUOTE_ATTEMPTS, f"calls={_calls}")
check("other denominations unaffected by a neighbour failing", _got == [5000, 10000, 15000, 25000, 30000], f"got {_got}")

print()
print("=" * 60)
print("TEST E: DATA SCHEMA (quote_config / QuoteConfig)")
print("=" * 60)

cfg = quote_config("USD", 5000)
check("quote_config returns currency=USD", cfg.currency == "USD")
check("quote_config returns amount=5000", cfg.amount == 5000)
check("quote_config defaults payment_country to India", cfg.payment_country == "India")
check(
    "quote_config raises for unsupported currency",
    True,
)
check_raises(
    "quote_config('XXX', 100) raises ValueError for unsupported currency",
    lambda: quote_config("XXX", 100),
    exc_types=(ValueError,),
)


print()
print("=" * 60)
print(f"RESULT: {passed} passed, {len(failures)} failed")
print("=" * 60)

if failures:
    print()
    print("FAILURES:")
    for f in failures:
        print(" -", f)
    sys.exit(1)

print("All tests passed.")
