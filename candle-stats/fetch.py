"""Download candles into data/ (public endpoints, no key).

data/<ID>_15m.csv  OKX perpetual, 15-minute, from listing (at most --days)
data/<ID>_1h.csv   Yahoo futures / stock, 1-hour, about two years (not for BTC)
"""
import argparse
import csv
import json
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE / "data"
MARKETS = json.loads((HERE / "markets.json").read_text(encoding="utf-8"))
STEP = 15 * 60 * 1000
PAGE = 100


def get(url):
    for attempt in range(7):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except OSError:
            time.sleep(1 + attempt)
    raise RuntimeError(f"kept failing: {url}")


def save(path, rows):
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ts", "open", "high", "low", "close"])
        w.writerows(rows[k] for k in sorted(rows))


def load(path):
    if not path.exists():
        return {}
    with path.open() as f:
        return {int(r[0]): r[:5] for r in list(csv.reader(f))[1:]}


def okx(m, days, listed):
    path = DATA / f"{m['id']}_15m.csv"
    rows = load(path)
    now = int(time.time() * 1000) // STEP * STEP
    start = max(now - days * 86400_000, listed)
    # ask only for pages that are not fully on disk
    pages = [a for a in range(now, start, -PAGE * STEP)
             if sum((a - k * STEP) in rows for k in range(1, PAGE + 1)) < PAGE]

    def one(after):
        time.sleep(0.3)
        return get(f"https://www.okx.com/api/v5/market/history-candles?instId={m['okx']}"
                   f"&bar=15m&limit={PAGE}&after={after}")["data"]

    with ThreadPoolExecutor(4) as pool:
        for data in pool.map(one, pages):
            for d in data:
                if d[8] == "1" and int(d[0]) >= start:
                    rows[int(d[0])] = d[:5]
    save(path, rows)
    ks = sorted(rows)
    print(f"{m['id']:<6}15m {len(ks):>6} candles, {sum(b - a != STEP for a, b in zip(ks, ks[1:]))} gaps, "
          f"{(ks[-1] - ks[0]) / 86400_000:.0f} days", flush=True)


def yahoo(m):
    path = DATA / f"{m['id']}_1h.csv"
    rows = load(path)
    r = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(m['yahoo'])}"
            "?interval=1h&range=730d")["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    for t, o, h, l, c in zip(r["timestamp"], q["open"], q["high"], q["low"], q["close"]):
        if None not in (o, h, l, c):
            rows[t * 1000] = [t * 1000, o, h, l, c]
    save(path, rows)
    print(f"{m['id']:<6}1h  {len(rows):>6} candles, {(max(rows) - min(rows)) / 86400_000:.0f} days", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=1100)
    days = ap.parse_args().days
    DATA.mkdir(exist_ok=True)
    inst = get("https://www.okx.com/api/v5/public/instruments?instType=SWAP")["data"]
    listed = {x["instId"]: int(x["listTime"]) for x in inst}
    for m in MARKETS:
        if m["yahoo"]:
            yahoo(m)
    for m in MARKETS:
        okx(m, days, listed[m["okx"]])
