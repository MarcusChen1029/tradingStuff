"""Real bid and ask quotes around the news, from Dukascopy's public datafeed (.bi5 files, no key), into data/duka/.

For each news time since 2020 (claims-only and speech-only times left out), for EURUSD and XAUUSD:
the tick files of the hours from 1 minute before to 30 minutes after it, and the day's 1-minute bid and ask candles.

python fetch_ticks.py size    ask the server how big a random sample is, download nothing
python fetch_ticks.py fetch   download what is not on disk yet (can be stopped and started again)
python fetch_ticks.py rest    only the news times after the end of the public copy (fetch_copy.py), slowly: one file every few seconds
"""
import http.client
import json
import random
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
OUT = DATA / "duka"
BASE = "https://datafeed.dukascopy.com/datafeed"
PAIRS = ("EURUSD", "XAUUSD")
MIN = 60_000


def news():
    ev = json.loads((DATA / "events.json").read_text(encoding="utf-8"))
    return [e["ts"] for e in ev if set(e["kinds"]) - {"Claims", "Speech"}]


def utc(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc)


def day_path(pair, d, side):
    return f"{pair}/{d.year}/{d.month - 1:02}/{d.day:02}/{side}_candles_min_1.bi5"      # their months start at 00


def hour_path(pair, h):
    return f"{pair}/{h.year}/{h.month - 1:02}/{h.day:02}/{h.hour:02}h_ticks.bi5"


def paths(t):
    hours = sorted({utc(m).replace(minute=0, second=0, microsecond=0) for m in (t - MIN, t, t + 30 * MIN - 1)})
    days = sorted({utc(m).date() for m in (t - 240 * MIN, t, t + 240 * MIN)})
    return [p for pair in PAIRS for p in [hour_path(pair, h) for h in hours] + [day_path(pair, d, s) for d in days for s in ("BID", "ASK")]]


def request(path, method="GET"):
    """Bytes (GET) or length (HEAD); None if the server has no such file."""
    for attempt in range(7):
        try:
            req = urllib.request.Request(f"{BASE}/{path}", headers={"User-Agent": "Mozilla/5.0"}, method=method)
            with urllib.request.urlopen(req, timeout=30) as r:
                return int(r.headers.get("Content-Length") or 0) if method == "HEAD" else r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
        except (OSError, ValueError):
            pass
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(path)


def size(files):
    random.seed(4)
    ticks, days = [f for f in files if "ticks" in f], [f for f in files if "candles" in f]
    total = 0
    for name, group in (("tick", ticks), ("day candle", days)):
        for pair in PAIRS:
            g = [f for f in group if f.startswith(pair)]
            with ThreadPoolExecutor(4) as pool:
                got = [n for n in pool.map(lambda f: request(f, "HEAD"), random.sample(g, 20)) if n is not None]
            est = sum(got) / len(got) * len(g) / 1e6
            total += est
            print(f"{pair} {name} files: {len(g)}, sample mean {sum(got) / len(got) / 1000:.0f} KB, largest {max(got) / 1000:.0f} KB -> about {est:.0f} MB")
    print(f"all together about {total:.0f} MB in {len(files)} files")


def fetch():
    """Two connections only, longer waits after each failure: the server answers 503 when it is busy.
    Whole news times in a fixed random order, so that a half finished download is still a fair sample."""
    times = news()
    random.seed(4)
    random.shuffle(times)
    todo = deque(f for f in dict.fromkeys(p for t in times for p in paths(t)) if not (OUT / f).exists())
    print(len(todo), "files to get", flush=True)
    t0, lock, seen = time.time(), threading.Lock(), dict(ok=0, bytes=0, missing=0, failed=0)

    def worker():
        con, wait = None, 1.0
        while True:
            with lock:
                if not todo:
                    return
                f = todo.popleft()
            try:
                con = con or http.client.HTTPSConnection("datafeed.dukascopy.com", timeout=90)      # opening one can take 20 s and more
                con.request("GET", "/datafeed/" + f, headers={"User-Agent": "Mozilla/5.0"})
                r = con.getresponse()
                status, body = r.status, r.read()
            except (OSError, http.client.HTTPException):
                con, status, body = None, 0, b""
            if status not in (200, 404):
                with lock:
                    seen["failed"] += 1
                    todo.insert(min(20, len(todo)), f)
                time.sleep(wait)
                wait = min(wait * 1.6, 45)
                continue
            wait = 1.0
            p = OUT / f
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".part")
            tmp.write_bytes(body if status == 200 else b"")
            tmp.replace(p)
            with lock:
                seen["ok"] += 1
                seen["bytes"] += len(body) if status == 200 else 0
                seen["missing"] += status == 404

    pool = [threading.Thread(target=worker, daemon=True) for _ in range(2)]
    for w in pool:
        w.start()
    while any(w.is_alive() for w in pool):
        time.sleep(30)
        print(f"{time.time() - t0:.0f} s: {seen['ok']} files, {seen['bytes'] / 1e6:.0f} MB, {seen['missing']} not on the server, "
              f"{seen['failed']} failed tries, {len(todo)} left", flush=True)


def rest(pause=3, give_up=4):
    """One connection. The server answered 429 to fetch(), so after a 429 this waits for minutes, and stops after a few in a row."""
    ends = {pair: datetime(2026, m, 1, tzinfo=timezone.utc).timestamp() * 1000 for pair, m in (("EURUSD", 5), ("XAUUSD", 4))}
    times = news()
    random.seed(4)
    random.shuffle(times)
    todo = [p for p in dict.fromkeys(p for t in times for p in paths(t) if t >= ends[p[:6]]) if not (OUT / p).exists()]
    print(len(todo), "files to get", flush=True)
    done = refused = 0
    while todo and refused < give_up:
        f = todo[0]
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{BASE}/{f}", headers={"User-Agent": "Mozilla/5.0"}), timeout=90) as r:
                body = r.read()
        except urllib.error.HTTPError as e:
            if e.code != 404:
                refused += 1
                wait = max(int(e.headers.get("Retry-After") or 0), 120 * refused)
                print(f"HTTP {e.code}, {done} files so far, waiting {wait} s", flush=True)
                time.sleep(wait)
                continue
            body = b""
        except (OSError, http.client.HTTPException):
            refused += 1
            time.sleep(60)
            continue
        refused = 0
        (OUT / f).parent.mkdir(parents=True, exist_ok=True)
        (OUT / f).with_suffix(".part").write_bytes(body)
        (OUT / f).with_suffix(".part").replace(OUT / f)
        todo.pop(0)
        done += 1
        time.sleep(pause)
    print(done, "files,", len(todo), "left", flush=True)


if __name__ == "__main__":
    all_files = sorted({p for t in news() for p in paths(t)})
    {"size": lambda: size(all_files), "fetch": fetch, "rest": rest}[sys.argv[1]]()
