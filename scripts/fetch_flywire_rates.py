import os
import csv
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from concurrent.futures import ProcessPoolExecutor, as_completed

from agents.flywire import CURRENCY_ROUTES, QUOTE_AMOUNTS, collect_currency_denominations

DATA_DIR = ROOT_DIR / "data"
LATEST_FILE = DATA_DIR / "flywire_latest.json"
HISTORY_FILE = DATA_DIR / "flywire_history.csv"

HISTORY_FIELDS = [
    "timestamp","currency","amount","inr_quote","effective_rate",
    "institution_country","institution","payment_country","funding_type",
    "loan_provider_type","loan_provider","payment_method","source_url","status",
]


def load_latest():
    if LATEST_FILE.exists():
        try:
            return json.loads(LATEST_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "updated_at": None,
        "source": "pay.flywire.com",
        "payment_route": "India -> Full Loan Financing -> Bank -> SBI -> Offline bank transfer",
        "denominations": QUOTE_AMOUNTS,
        "quotes": {},
    }


def merge_latest(records):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = load_latest()
    payload["source"] = "pay.flywire.com"
    payload["payment_route"] = "India -> Full Loan Financing -> Bank -> SBI -> Offline bank transfer"
    payload["denominations"] = QUOTE_AMOUNTS
    payload["routes"] = CURRENCY_ROUTES
    quotes = payload.setdefault("quotes", {})

    for record in records:
        quotes.setdefault(record["currency"], {})[str(record["amount"])] = record

    timestamps = [
        r.get("timestamp")
        for currency_quotes in quotes.values()
        if isinstance(currency_quotes, dict)
        for r in currency_quotes.values()
        if isinstance(r, dict) and r.get("timestamp")
    ]
    payload["updated_at"] = max(timestamps) if timestamps else None
    LATEST_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def append_history(records):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    exists = HISTORY_FILE.exists() and HISTORY_FILE.stat().st_size > 0
    with HISTORY_FILE.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=HISTORY_FIELDS, extrasaction="ignore")
        if not exists:
            writer.writeheader()
        for record in records:
            writer.writerow({field: record.get(field, "") for field in HISTORY_FIELDS})


def print_summary(currency, records):
    print()
    print("================================")
    print(f"{currency} FLYWIRE QUOTE SUMMARY")
    print("================================")
    for r in records:
        print(
            f"{currency} {r['amount']:>6,} | "
            f"INR {r['inr_quote']:>12,.2f} | "
            f"Rate {r['effective_rate']:.4f}"
        )


def _collect_one(currency):
    """Runs in a worker process."""
    route = CURRENCY_ROUTES[currency]
    print(f"START {currency}: {route['institution_country']} -> {route['institution']}", flush=True)
    return collect_currency_denominations(currency, headless=True)


def main():
    currencies = list(CURRENCY_ROUTES.keys())
    total = len(currencies) * len(QUOTE_AMOUNTS)

    print("================================")
    print("PROJECT FLY - FLYWIRE CONTROLLER")
    print("================================")
    print("Phase V3.4: Multi-currency quote capture")
    print("Currencies:", ", ".join(currencies))
    print("Denominations:", ", ".join(f"{a:,}" for a in QUOTE_AMOUNTS))
    print("Total planned quotes:", total)

    completed = 0
    failed_currencies = []  # currencies that raised before returning anything
    partial_currencies = []  # currencies that returned fewer records than planned

    # Currencies are independent (each quote uses its own fresh browser),
    # so run several at once. This cut a ~18 minute run to a fraction.
    # Results are saved in this (main) process as each currency finishes,
    # so files are never written concurrently.
    workers = max(1, min(len(currencies), int(os.environ.get("FLYWIRE_WORKERS", "4"))))
    print(f"Running {len(currencies)} currencies with {workers} parallel workers.", flush=True)

    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_collect_one, currency): currency
            for currency in currencies
        }

        for future in as_completed(futures):
            currency = futures[future]

            try:
                records = future.result()

            except Exception as exc:
                # A currency-level failure must not stop the others and
                # must not touch the data files for this currency.
                print(f"CURRENCY {currency} FAILED ENTIRELY: {exc}", flush=True)
                failed_currencies.append(currency)
                continue

            if records:
                merge_latest(records)
                append_history(records)
                print_summary(currency, records)

            completed += len(records)

            if len(records) < len(QUOTE_AMOUNTS):
                partial_currencies.append(
                    (currency, len(records), len(QUOTE_AMOUNTS))
                )

            print(f"Saved {completed}/{total} planned quotes so far.", flush=True)

    failed_quote_count = total - completed

    print()
    print("================================")
    print("FLYWIRE V3.4 RUN SUMMARY")
    print("================================")

    for currency in CURRENCY_ROUTES:
        print(f"{currency}: {len(QUOTE_AMOUNTS)} quotes planned")

    print()
    print(f"Total planned: {total}")
    print(f"Total successful: {completed}")
    print(f"Total failed: {failed_quote_count}")

    if failed_currencies:
        print()
        print(
            "Currencies that failed entirely: "
            + ", ".join(failed_currencies)
        )

    if partial_currencies:
        print()
        print("Currencies with partial results:")
        for currency, got, planned in partial_currencies:
            print(f"  {currency}: {got}/{planned} quotes")

    print()
    print("flywire_latest.json updated with all successful quotes.")
    print("flywire_history.csv updated with all successful quotes.")

    if failed_quote_count > 0:
        print()
        print(
            f"EXITING NON-ZERO: {failed_quote_count} of {total} "
            "planned quotes did not complete successfully."
        )
        sys.exit(1)

    print()
    print("All planned quotes captured successfully.")


if __name__ == "__main__":
    main()
