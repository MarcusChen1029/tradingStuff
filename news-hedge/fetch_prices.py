"""1-minute OKX candles into data/<ID>.npz (ts, o, h, l, c, v). Public endpoint, no key. Can be stopped and started again.

XAU: every minute since listing. BTC, QQQ: from 4 hours before to 6 hours after each news time and each comparison time.
python fetch_prices.py XAU | BTC | QQQ | 1s
"""
import http.client
import json
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

DATA = Path(__file__).parent / "data"
MIN, HOUR, DAY = 60_000, 3600_000, 86400_000
INST = {"XAU": ("XAU-USDT-SWAP", 1744185600000), "BTC": ("BTC-USDT-SWAP", 1577836800000), "QQQ": ("QQQ-USDT-SWAP", 1772582400000)}
TURN, last = threading.Lock(), [0.0]


def get(url):
    for attempt in range(8):
        with TURN:                                   # OKX allows 20 requests per 2 seconds
            wait = last[0] + 0.112 - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            last[0] = time.monotonic()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
                j = json.load(r)
            if j["code"] == "0":
                return j["data"]
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            pass
        time.sleep(1 + attempt)
    raise RuntimeError(url)


def controls(events, start):
    """For each news time: the same New York clock time on the nearest weekday (1 to 6 days away) with no news within 2 hours."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    allts = np.array(sorted(e["ts"] for e in json.loads((DATA / "events.json").read_text(encoding="utf-8"))))
    used, out = set(), []
    for e in events:
        t = datetime.fromtimestamp(e / 1000, ny)
        for d in (-1, 1, -2, 2, -3, 3, -4, 4, -5, 5, -6, 6):
            c = t + timedelta(d)
            ts = int(c.timestamp() * 1000)
            if c.weekday() < 5 and ts not in used and start + 5 * HOUR < ts < time.time() * 1000 - 7 * HOUR and np.abs(allts - ts).min() > 2 * HOUR:
                used.add(ts)
                out.append(ts)
                break
    return out


def news(mid):
    """News times used for one market (BTC leaves out claims-only and speech-only times to keep the download short)."""
    ev = json.loads((DATA / "events.json").read_text(encoding="utf-8"))
    skip = {"Claims", "Speech"} if mid == "BTC" else set()
    return [e["ts"] for e in ev if e["ts"] > INST[mid][1] + 5 * HOUR and set(e["kinds"]) - skip]


def fetch(mid, bar="1m", step=MIN, tag="", ends=None):
    inst, start = INST[mid]
    if ends is None:
        if mid == "XAU":
            now = int(time.time() * 1000) // MIN * MIN
            ends = list(range(start + 300 * MIN, now, 300 * MIN)) + [now]
        else:
            ev = news(mid)
            con = controls(ev, start)
            (DATA / f"{mid}_controls.json").write_text(json.dumps(con))
            ends = sorted({t + k * 300 * MIN - 4 * HOUR for t in ev + con for k in (1, 2)})
    print(mid, bar, len(ends), "requests, about", round(len(ends) * 0.115 / 60, 1), "min", flush=True)
    t0 = time.time()
    with ThreadPoolExecutor(6) as pool:
        got = list(pool.map(lambda e: get(f"https://www.okx.com/api/v5/market/history-candles?instId={inst}&bar={bar}&limit=300&after={e}"), ends))
    rows = {int(r[0]): [float(x) for x in r[1:6]] for g in got for r in g if r[8] == "1"}
    ts = np.array(sorted(rows), dtype=np.int64)
    tmp = DATA / f"{mid}{tag}.part.npz"
    np.savez_compressed(tmp, ts=ts, x=np.array([rows[t] for t in ts]))
    tmp.replace(DATA / f"{mid}{tag}.npz")
    print(mid, bar, len(ts), "candles", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "1s":                                  # about the last three months: from 2 minutes before to 28 minutes after each news time
        for m in ("XAU", "BTC", "QQQ"):
            recent = [t for t in news(m) if t > time.time() * 1000 - 88 * DAY]
            fetch(m, "1s", 1000, "_1s", [t - 2 * MIN + k * 300_000 for t in recent for k in range(1, 7)])
    else:
        fetch(what)
