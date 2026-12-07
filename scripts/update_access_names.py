"""Rebuilds the allowed-name list in index.html from the ALLOWED_NAMES secret.

ALLOWED_NAMES is a comma- or newline-separated list, e.g. "Asha, Ravi, Meera".
Only salted SHA-256 hashes are written into the page, never the names.
Matching ignores capitalisation and extra spaces, same as the page does.
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

SALT = "project-fly::"
INDEX = Path(__file__).resolve().parent.parent / "index.html"
BEGIN = "// ACCESS-LIST-BEGIN"
END = "// ACCESS-LIST-END"


def normalise(name):
    return re.sub(r"\s+", " ", name.strip().lower())


def main():
    raw = os.environ.get("ALLOWED_NAMES", "")
    names = [normalise(n) for n in re.split(r"[,\n]", raw) if n.strip()]
    names = list(dict.fromkeys(names))  # drop duplicates, keep order

    if not names:
        print("ALLOWED_NAMES is empty or missing. Leaving index.html unchanged.")
        sys.exit(1)

    hashes = [hashlib.sha256((SALT + n).encode()).hexdigest() for n in names]

    text = INDEX.read_text(encoding="utf-8")
    start = text.index(BEGIN)
    start_line_end = text.index("\n", start) + 1
    end = text.index(END)
    indent = "    "
    new_block = f"{indent}const ALLOWED = {json.dumps(hashes)};\n{indent}"
    updated = text[:start_line_end] + new_block + text[end:]

    if updated == text:
        print(f"Access list already up to date ({len(names)} names).")
        return

    INDEX.write_text(updated, encoding="utf-8")
    print(f"Access list updated: {len(names)} names.")


if __name__ == "__main__":
    main()
