"""1-minute OKX candles into data/<ID>.npz: every US trading morning (06:30-11:29 New York) and the hours around each news time. Restartable."""
import http.client, json, sys, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
DATA, NEWS = HERE / "data", HERE.parent / "news-hedge/data"
NY, MIN = ZoneInfo("America/New_York"), 60_000
HOL = {date(2026, *x) for x in [(1,1),(1,19),(2,16),(4,3),(5,25),(6,19),(7,3),(9,7),(11,26),(12,25)]}      # NYSE closed
FED = HOL | {date(2026,10,12), date(2026,11,11)}
MACRO = "XAU XAG QQQ SPY BTC SOXL NVDA TSLA AAPL MSTR COIN".split()
TURN, last = threading.Lock(), [0.0]

def get(url):
    for a in range(9):
        with TURN:
            w = last[0] + 0.112 - time.monotonic()
            if w > 0: time.sleep(w)
            last[0] = time.monotonic()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r: j = json.load(r)
            if j["code"] == "0": return j["data"]
        except (OSError, ValueError, KeyError, http.client.HTTPException): pass
        time.sleep(1 + a)
    raise RuntimeError(url)

def ms(d, h, m): return int(datetime(d.year, d.month, d.day, h, m, tzinfo=NY).timestamp() * 1000)
def days(a=date(2026,2,25), b=date(2026,12,28)):
    return [d for d in (a + timedelta(i) for i in range((b - a).days + 1)) if d.weekday() < 5 and d not in HOL]
def eia(wd):
    out = []
    for d in days():
        mon = d - timedelta(d.weekday())
        if d.weekday() == wd and not any(mon + timedelta(i) in FED for i in range(5)): out.append(ms(d, 10, 30))
    return out
def macro():
    return [(e["ts"], "+".join(e["kinds"])) for e in json.loads((NEWS / "events.json").read_text(encoding="utf-8")) if {"CPI","NFP","FOMC"} & set(e["kinds"])]
NOT_US = set("ANTHROPIC OPENAI MINIMAX ZHIPU SAMSUNG SKHYNIX".split())       # pre-IPO or listed in Asia
def universe():
    i = pd.read_csv(NEWS / "inst.csv"); i["id"] = i.instId.str.replace("-USDT-SWAP", "")
    return i[(i.instCategory == 3) & (i.musd >= 1) & (i.listed <= "2026-08-01") & ~i.id.isin(NOT_US)]
def events(sym):
    e = [t for t, _ in macro()] if sym in MACRO else []
    if sym in ("CL","BZ"): e += eia(2)
    if sym == "NG": e += eia(3)
    p = DATA / "earnings.json"
    if p.exists(): e += [x["t"] for x in json.loads(p.read_text()) if x["sym"] == sym]
    return e

def fetch(sym, listed, morning):
    ends = {ms(d, 11, 30) for d in days() if d >= listed} if morning else set()
    lo = int(datetime(listed.year, listed.month, listed.day, tzinfo=NY).timestamp() * 1000)
    for t in events(sym):
        if t - 300 * MIN > lo: ends |= {t + 150 * MIN, t - 150 * MIN}
    f, rows = DATA / f"{sym}.npz", {}
    done = set()
    if f.exists():
        z = np.load(f); rows = dict(zip(z["ts"].tolist(), z["x"].tolist())); done = set(z["ends"].tolist())
    todo = sorted(ends - done)
    if todo:
        with ThreadPoolExecutor(6) as p:
            for g in p.map(lambda e: get(f"https://www.okx.com/api/v5/market/history-candles?instId={sym}-USDT-SWAP&bar=1m&limit=300&after={e}"), todo):
                for r in g:
                    if r[8] == "1": rows[int(r[0])] = [float(v) for v in r[1:6]]
        ts = np.array(sorted(rows), np.int64)
        np.savez_compressed(f, ts=ts, x=np.array([rows[t] for t in ts]), ends=np.array(sorted(done | ends)))
    print(sym, len(rows), "candles,", len(todo), "requests", flush=True)

if __name__ == "__main__":
    u = universe(); L = dict(zip(u.id, u.listed)); print(len(L), "stocks and ETFs", flush=True)
    i = pd.read_csv(NEWS / "inst.csv"); A = dict(zip(i.instId.str.replace("-USDT-SWAP", ""), i.listed))
    for s in ["CL","BZ","NG","XAG"] + list(L):
        fetch(s, date.fromisoformat(A[s]), s in L)
