"""Public OFR financial stress monitor; never read private trading data."""
import csv, io, math, os
from datetime import date, datetime, timezone, timedelta
from urllib.request import Request, urlopen
SOURCE = "https://www.financialresearch.gov/financial-stress-index/"
CSV_URL = SOURCE + "data/fsi.csv"
FIELDS = ("OFR FSI", "Credit", "Equity valuation", "Funding", "Safe assets", "Volatility")
REGIONS = ("United States", "Other advanced economies", "Emerging markets")
MAX_BYTES = 3_000_000
MAX_AGE_DAYS = 7  # OFR releases two US business days behind; calendar holiday allowance
MAX_FETCH_AGE_HOURS = 30

def unavailable():
    return {"available": False, "reason": "No recent verified public snapshot. Visit the official source for the latest available release."}

def from_csv(text, now):
    """Validate government-published aggregate index, not licensed inputs."""
    rows = []
    previous = None
    for row in csv.DictReader(io.StringIO(text)):
        stamp = date.fromisoformat(row["Date"])
        if previous and stamp <= previous: raise ValueError("duplicate or unordered observation")
        if stamp > now.date(): raise ValueError("future observation")
        previous = stamp
        vals = {f: float(row[f]) for f in FIELDS + REGIONS}
        if not all(math.isfinite(v) for v in vals.values()): raise ValueError("non-finite")
        if abs(sum(vals[f] for f in FIELDS[1:]) - vals[FIELDS[0]]) > .015: raise ValueError("inconsistent category totals")
        # Historical regional totals can differ from overall; source values are published as-is.
        rows.append((stamp, vals))
    if len(rows) < 40: raise ValueError("not enough sessions")
    stamp, vals = rows[-1]
    if (now.date()-stamp).days > MAX_AGE_DAYS: return unavailable()
    last40 = rows[-40:]
    stress = sum(x[1]["OFR FSI"] > 0 for x in last40)
    count20 = sum(x[1]["OFR FSI"] > 0 for x in last40[-20:])
    value = vals["OFR FSI"]
    expire = min(now + timedelta(hours=MAX_FETCH_AGE_HOURS),
                 datetime.combine(stamp + timedelta(days=MAX_AGE_DAYS+1), datetime.min.time(), timezone.utc))
    return {"available": True, "observed": stamp.isoformat(), "fetched": now.isoformat(),
            "expires": expire.isoformat(), "value": value, "regime": "Above-average stress" if value > 0 else "Below-average stress" if value < 0 else "At average",
            "categories": [(f, vals[f]) for f in FIELDS[1:]],
            "regions": [(f, vals[f]) for f in REGIONS], "stress40": stress, "stress20": count20,
            "history": [{"date": d.isoformat(), "value": v["OFR FSI"]} for d,v in last40]}

def load(now=None):
    now = now or datetime.now(timezone.utc)
    try:
        fixture = os.environ.get("RISK_MONITOR_CSV")
        if fixture and os.environ.get("REQUIRE_FRESH_DATA"):
            raise ValueError("fixture cannot be used in production")
        if fixture:
            with open(fixture, encoding="utf-8") as handle: content = handle.read(MAX_BYTES+1)
        elif os.environ.get("SKIP_FETCH"):
            return unavailable()
        else:
            with urlopen(Request(CSV_URL, headers={"User-Agent": "MapleDividends educational dashboard; hello@mapledividends.com"}), timeout=20) as resp:
                content = resp.read(MAX_BYTES+1).decode("utf-8-sig")
        if len(content) > MAX_BYTES: raise ValueError("oversized source")
        return from_csv(content,now)
    except (OSError, KeyError, TypeError, ValueError, csv.Error) as exc:
        print("Market risk monitor unavailable:", type(exc).__name__)
        return unavailable()
