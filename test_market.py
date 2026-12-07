"""Offline tests for agents/market.py (network is mocked)."""
import sys
from unittest import mock
import agents.market as m

passed = failed = 0
def check(name, cond, detail=""):
    global passed, failed
    if cond: passed += 1; print("  PASS", name)
    else: failed += 1; print("  FAIL", name, detail)

def yahoo(price, t=1796000000):
    return {"chart": {"result": [{"meta": {"regularMarketPrice": price, "regularMarketTime": t}}]}}

class Resp:
    def __init__(self, payload, ok=True): self.payload, self.ok = payload, ok
    def raise_for_status(self):
        if not self.ok: raise RuntimeError("HTTP 429")
    def json(self): return self.payload

PRICES = {"USD":94.8,"CAD":66.5,"AUD":62.3,"GBP":122.6,"EUR":102.2,"SGD":73.0,"AED":25.8,"NZD":51.0}
DAILY = {"result":"success","time_last_update_utc":"Mon, 07 Dec 2026 00:02:31 +0000",
         "rates":{"INR":93.1553,"CAD":1.4231,"AUD":1.5190,"GBP":0.7703,"EUR":0.9241,"SGD":1.2956,"AED":3.6725,"NZD":1.8590}}

def fake_get_factory(yahoo_mode):
    def fake_get(url, **kw):
        if "finance.yahoo.com" in url:
            if yahoo_mode == "down": return Resp({}, ok=False)
            cur = url.split("/chart/")[1][:3]
            if yahoo_mode == "missing_aed" and cur == "AED": return Resp({"chart":{"result":None}})
            if yahoo_mode == "garbage" and cur == "GBP": return Resp(yahoo(1.2))   # out of valid range
            return Resp(yahoo(PRICES[cur]))
        if "open.er-api.com" in url: return Resp(DAILY)
        raise RuntimeError("unexpected url " + url)
    return fake_get

def run(mode):
    with mock.patch.object(m.requests, "get", side_effect=fake_get_factory(mode)), mock.patch.object(m.time, "sleep"):
        return m.collect()

print("parse_intraday_payload")
check("good payload", m.parse_intraday_payload(yahoo(94.5, 5)) == (94.5, 5))
for bad in [{}, {"chart":{"result":None}}, yahoo(0), yahoo(-3), {"chart":{"result":[{"meta":{}}]}}]:
    try: m.parse_intraday_payload(bad); check("rejects bad payload", False, str(bad))
    except RuntimeError: check("rejects bad payload", True)

print("collect: intraday healthy")
r = run("ok")
check("uses intraday source", r["source"] == m.INTRADAY_LABEL and r["is_fallback"] is False, r["source"])
check("all 8 currencies, exact values", r["rates"] == {k: round(v,4) for k,v in PRICES.items()}, r["rates"])
check("timestamp is IST iso", r["source_timestamp"] and r["source_timestamp"].endswith("+05:30"), r["source_timestamp"])

print("collect: yahoo down -> daily fallback, clearly flagged")
r = run("down")
check("falls back to daily feed", "daily fallback" in r["source"] and r["is_fallback"] is True, r["source"])
check("daily USD value", abs(r["rates"]["USD"] - 93.1553) < 1e-6, r["rates"])

print("collect: one currency missing -> no mixing of sources")
r = run("missing_aed")
check("whole result switches to daily (never a live/daily mix)", r["is_fallback"] is True and len(r["rates"]) == 8, r)

print("collect: out-of-range intraday price rejected")
r = run("garbage")
check("garbage GBP quote -> falls back instead of publishing it", r["is_fallback"] is True and r["rates"]["GBP"] > 90, r["rates"])

print("collect: everything down -> raises (no invented numbers)")
with mock.patch.object(m.requests, "get", side_effect=RuntimeError("net down")), mock.patch.object(m.time, "sleep"):
    try: m.collect(); check("raises", False)
    except RuntimeError: check("raises when every source fails", True)

print(f"\nRESULT: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
