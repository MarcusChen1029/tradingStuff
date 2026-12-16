"""Download candles into data/ (public endpoints, no key).

data/<ID>_15m.csv  OKX perpetual, 15-minute, from listing (at most --days)
data/<ID>_5m.csv   OKX perpetual, 5-minute, last 90 days (odds of a 15m candle still forming)
data/<ID>_1h.csv   Yahoo futures / stock, 1-hour, about two years (not for BTC)
"""
import argparse
import csv
import http.client
import json
import os
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE / "data"
HOUR = 3600_000
MARKETS = json.loads((HERE / "markets.json").read_text(encoding="utf-8"))
PAGE = 300
TURN = threading.Lock()


def get(url, pick=lambda j: j):
    """pick(reply) for the parsed JSON reply; a cut, empty or non-JSON reply is asked for again."""
    for attempt in range(7):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return pick(json.load(r))
        except (OSError, ValueError, IndexError, http.client.HTTPException):
            time.sleep(1 + attempt)
    raise RuntimeError(f"kept failing: {url}")


def save(path, rows):
    """Write next to the file and swap it in, so a stop half way never leaves a cut line."""
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ts", "open", "high", "low", "close"])
        w.writerows(rows[k] for k in sorted(rows))
    for attempt in range(20):
        try:
            return os.replace(tmp, path)
        except PermissionError:               # another program is reading it
            time.sleep(.2)
    raise PermissionError(path)


def load(path):
    """{time: row}; a row without five numbers (a cut line) is left out, so it is downloaded again."""
    if not path.exists():
        return {}
    out = {}
    with path.open(newline="") as f:
        for r in list(csv.reader(f))[1:]:
            try:
                [float(x) for x in r[:5]]
                if len(r) >= 5:
                    out[int(r[0])] = r[:5]
            except ValueError:
                pass
    return out


def same(a, b):
    """Do two {time: row} hold the same numbers?"""
    return a.keys() == b.keys() and all(list(map(float, a[k])) == list(map(float, b[k])) for k in a)


def okx(m, minutes, days, listed):
    path = DATA / f"{m['id']}_{minutes}m.csv"
    STEP = minutes * 60_000
    rows = load(path)
    before = dict(rows)
    now = int(time.time() * 1000) // STEP * STEP
    start = -(-max(now - days * 86400_000, listed) // STEP) * STEP

    def one(after):
        with TURN:                             # OKX allows 20 requests per 2 seconds
            time.sleep(0.11)
        return get(f"https://www.okx.com/api/v5/market/history-candles?instId={m['okx']}"
                   f"&bar={minutes}m&limit={PAGE}&after={after}")["data"]

    for attempt in range(5):                   # a candle is marked final a moment after it closes
        if now - STEP in rows:
            break
        time.sleep(attempt)
        for d in one(now):
            if d[8] == "1":
                rows[int(d[0])] = d[:5]
    # ask only for pages that are not fully on disk
    pages = [a for a in range(now, start, -PAGE * STEP)
             if any(t not in rows for t in range(max(a - PAGE * STEP, start), a, STEP))]
    with ThreadPoolExecutor(4) as pool:
        for data in pool.map(one, pages):
            for d in data:
                if d[8] == "1" and int(d[0]) >= start:
                    rows[int(d[0])] = d[:5]
    if minutes == 5:                           # the 5-minute files keep only their span
        rows = {k: v for k, v in rows.items() if k >= start}
    if not same(rows, before):
        save(path, rows)
    ks = sorted(rows)
    print(f"{m['id']:<6}{minutes}m {len(ks):>6} candles, {sum(b - a != STEP for a, b in zip(ks, ks[1:]))} gaps, "
          f"{(ks[-1] - ks[0]) / 86400_000:.0f} days", flush=True)


def yahoo(m):
    path = DATA / f"{m['id']}_1h.csv"
    before = load(path)
    rows = {t: v for t, v in before.items() if t % (HOUR // 2) == 0}   # Yahoo adds a row for the live price
    now = int(time.time() * 1000)
    span = "5d" if rows and now - max(rows) < 4 * 86400_000 else "730d"
    r = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(m['yahoo'])}"
            f"?interval=1h&range={span}", lambda j: j["chart"]["result"][0])
    q = r["indicators"]["quote"][0]
    for t, o, h, l, c in zip(r["timestamp"], q["open"], q["high"], q["low"], q["close"]):
        if None not in (o, h, l, c) and t * 1000 % (HOUR // 2) == 0 and t * 1000 + HOUR <= now:
            rows[t * 1000] = [t * 1000, o, h, l, c]
    if not same(rows, before):
        save(path, rows)
    print(f"{m['id']:<6}1h  {len(rows):>6} candles, {(max(rows) - min(rows)) / 86400_000:.0f} days", flush=True)


def refresh(days=1100):
    """Bring every file up to the last finished candle. A market that fails keeps its old data."""
    DATA.mkdir(exist_ok=True)
    inst = get("https://www.okx.com/api/v5/public/instruments?instType=SWAP")["data"]
    listed = {x["instId"]: int(x["listTime"]) for x in inst}
    jobs = [(yahoo, m) for m in MARKETS if m["yahoo"]] + [(lambda m: okx(m, 15, days, listed[m["okx"]]), m) for m in MARKETS]
    jobs += [(lambda m: okx(m, 5, 90, listed[m["okx"]]), m) for m in MARKETS]

    def one(job):
        try:
            job[0](job[1])
        except Exception as e:
            print(job[1]["id"], "not updated:", e, flush=True)
            return job[1]["id"]

    with ThreadPoolExecutor(6) as pool:
        return sorted({i for i in pool.map(one, jobs) if i})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=1100)
    refresh(ap.parse_args().days)
