"""Builds the locked index.html from the readable index.src.html.

The dashboard (markup between PF-APP-BEGIN/END and the <script id="pf-app">)
is encrypted with a random key. That key is wrapped once per allowed name
(PBKDF2 + AES-GCM), so any one valid name opens the dashboard. Nothing in the
output reveals the names or the dashboard content.

Usage:  ALLOWED_NAMES="name one, name two" python3 scripts/build_site.py
Exit codes: 0 built, 2 no names given (nothing written).
"""
import base64
import json
import os
import random
import re
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "index.src.html"
OUT = ROOT / "index.html"
ITERATIONS = 600_000


def b64(data):
    return base64.b64encode(data).decode("ascii")


def normalise(name):
    return re.sub(r"\s+", " ", name.strip().lower())


def derive(name, salt):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS)
    return kdf.derive(normalise(name).encode("utf-8"))


def build(names, src_text):
    app = re.search(r"<!-- PF-APP-BEGIN -->(.*?)<!-- PF-APP-END -->", src_text, re.S)
    js = re.search(r'<script id="pf-app">(.*?)</script>', src_text, re.S)
    if not app or not js:
        raise SystemExit("index.src.html is missing the PF-APP markers or the pf-app script.")

    payload = json.dumps({"html": app.group(1), "js": js.group(1)}).encode("utf-8")

    content_key = os.urandom(32)
    salt = os.urandom(16)
    iv = os.urandom(12)
    ciphertext = AESGCM(content_key).encrypt(iv, payload, None)

    wraps = []
    for name in names:
        wrap_iv = os.urandom(12)
        wraps.append({"iv": b64(wrap_iv),
                      "ct": b64(AESGCM(derive(name, salt)).encrypt(wrap_iv, content_key, None))})
    random.SystemRandom().shuffle(wraps)  # order must not reveal who is who

    vault = {"v": 1, "iter": ITERATIONS, "salt": b64(salt), "wraps": wraps,
             "iv": b64(iv), "ct": b64(ciphertext)}

    out = src_text
    out = out.replace(app.group(0), "")
    out = out.replace(js.group(0), "")
    if "/*PF_VAULT*/null" not in out:
        raise SystemExit("index.src.html is missing the /*PF_VAULT*/null placeholder.")
    out = out.replace("/*PF_VAULT*/null", json.dumps(vault), 1)
    return out


def main():
    raw = os.environ.get("ALLOWED_NAMES", "")
    names = list(dict.fromkeys(normalise(n) for n in re.split(r"[,\n]", raw) if n.strip()))
    if not names:
        print("ALLOWED_NAMES is empty or missing. index.html left unchanged.")
        sys.exit(2)
    OUT.write_text(build(names, SRC.read_text(encoding="utf-8")), encoding="utf-8")
    print(f"Built index.html with {len(names)} allowed names ({OUT.stat().st_size:,} bytes).")


if __name__ == "__main__":
    main()
