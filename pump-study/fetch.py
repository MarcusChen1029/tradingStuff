"""Download OKX's own daily bulk files (1-minute candles of EVERY swap that traded that day,
so coins that were delisted later are in here too) and pack them into compact arrays.

Out (PUMP_DATA, default ./data):
  meta.json      symbols, first minute, number of minutes
  c.f4 v.f4      close, USDT turnover          [symbol, minute]
  o.f2 h.f2 l.f2 open/high/low as x/close - 1  [symbol, minute]
  funding.parquet
Run:  python fetch.py            (about 3 minutes for two years, 8 worker processes)
"""
import datetime as dt, io, json, os, sys, time, urllib.request, zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd, pyarrow as pa, pyarrow.csv as pc, pyarrow.compute as pcp

DATA = Path(os.environ.get("PUMP_DATA", Path(__file__).parent / "data"))
FIRST, LAST = dt.date(2024, 12, 23), dt.date(2026, 12, 22)       # file dates are UTC+8 days
DAYS = [FIRST + dt.timedelta(days=i) for i in range((LAST - FIRST).days + 1)]
T0 = int(dt.datetime(FIRST.year, FIRST.month, FIRST.day, tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp() * 1000)
NMIN = len(DAYS) * 1440
FIELDS = {"c": "f4", "v": "f4", "o": "f2", "h": "f2", "l": "f2"}
CDN = "https://static.okx.com/cdn/okex/traderecords"


def get(url, tries=6):
    for a in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read()
        except Exception as e:
            if a == tries - 1:
                raise RuntimeError(f"{url}: {e}")
            time.sleep(1 + a)


def table(day, kind="candlesticks", name="candlesticks"):
    z = zipfile.ZipFile(io.BytesIO(get(f"{CDN}/{kind}/daily/{day:%Y%m%d}/allswap-{name}-{day:%Y-%m-%d}.zip")))
    return pc.read_csv(io.BytesIO(z.read(z.namelist()[0])), read_options=pc.ReadOptions(use_threads=False))


def names(day):
    return pcp.unique(table(day)["instrument_name"]).to_pylist()


def pack(job):
    k, day, syms = job
    t = table(day)
    ids = pcp.index_in(t["instrument_name"], pa.array(syms))
    keep = pcp.is_valid(ids).to_numpy(zero_copy_only=False)
    unseen = sorted(set(pcp.unique(t["instrument_name"]).to_pylist()) - set(syms))
    i = ids.to_numpy(zero_copy_only=False)[keep].astype(np.int64)
    col = {n: t[n].to_numpy()[keep].astype("f8") for n in ("open", "high", "low", "close", "vol_quote")}
    m = (t["open_time"].to_numpy()[keep] - T0) // 60000 - k * 1440
    ok = (m >= 0) & (m < 1440) & (col["close"] > 0)
    block = {f: np.full((len(syms), 1440), np.nan, FIELDS[f]) for f in FIELDS}
    i, m = i[ok], m[ok]
    c = col["close"][ok]
    block["c"][i, m] = c
    block["v"][i, m] = col["vol_quote"][ok]
    for f, n in (("o", "open"), ("h", "high"), ("l", "low")):
        block[f][i, m] = col[n][ok] / c - 1
    for f, ty in FIELDS.items():
        mm = np.memmap(DATA / f"{f}.{ty}", ty, "r+", shape=(len(syms), NMIN))
        mm[:, k * 1440:(k + 1) * 1440] = block[f]
        del mm
    return k, int(keep.sum()), int((~ok).sum()), unseen


def funding(t):
    def one(d):
        x = table(d, "swaprates", "fundingrates").to_pandas()
        for c in x.columns:                                    # some days carry text or blanks in the number columns
            if c != "instrument_name": x[c] = pd.to_numeric(x[c], errors="coerce")
        return x
    with ThreadPoolExecutor(16) as ex:
        f = pd.concat(ex.map(one, DAYS), ignore_index=True)
    f.to_parquet(DATA / "funding.parquet")
    print("funding", f.shape, list(f.columns), "not a number:", f.isna().sum().to_dict(), f"{time.time()-t:.0f}s", flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["funding"]:
        sys.exit(funding(time.time()))
    DATA.mkdir(parents=True, exist_ok=True)
    t = time.time()
    live = json.loads(get("https://www.okx.com/api/v5/public/instruments?instType=SWAP"))["data"]
    cat = {x["instId"]: x["instCategory"] for x in live}
    with ProcessPoolExecutor(8) as ex:
        seen = set()
        for r in ex.map(names, DAYS[::10] + [DAYS[-1]]):
            seen |= set(r)
        usdt = sorted(s for s in seen if s.endswith("-USDT-SWAP"))
        syms = [s for s in usdt if cat.get(s, "?") in "1?"]       # live crypto, plus everything already delisted
        json.dump({"syms": syms, "live": {s: cat.get(s) for s in usdt}, "t0": T0, "nmin": NMIN,
                   "listTime": {x["instId"]: int(x["listTime"]) for x in live}}, open(DATA / "meta.json", "w"))
        print(f"{len(usdt)} USDT swaps seen, {len(syms)} kept, of which {sum(s not in cat for s in syms)} delisted; {time.time()-t:.0f}s", flush=True)
        for f, ty in FIELDS.items():
            with open(DATA / f"{f}.{ty}", "wb") as fh:
                fh.truncate(len(syms) * NMIN * np.dtype(ty).itemsize)
        unseen, bad, rows = {}, 0, 0
        for k, n, b, un in ex.map(pack, [(k, d, syms) for k, d in enumerate(DAYS)]):
            rows += n; bad += b
            for s in un:
                if s.endswith("-USDT-SWAP") and s not in usdt:
                    unseen[s] = unseen.get(s, 0) + 1
            if k % 100 == 0:
                print(f"day {k}/{len(DAYS)} {time.time()-t:.0f}s", flush=True)
        print(f"rows {rows:,}, dropped {bad}, symbols missed by the 10-day scan {unseen}", flush=True)
    funding(t)
