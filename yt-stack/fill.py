"""Days missing from the monthly kline files are taken from the daily files. Prints what is still missing."""
import io, json, pathlib, urllib.request, urllib.error, zipfile
import pandas as pd
HERE = pathlib.Path(__file__).parent
COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "count", "taker_buy_volume", "taker_buy_quote_volume", "ignore"]
for c in json.loads((HERE / "universe.json").read_text()):
    p = HERE / "data" / f"{c}_k5.parquet"
    k = pd.read_parquet(p)
    have = k.groupby(k.t.dt.normalize()).size()
    days = [d for d in pd.date_range(have.index[0], have.index[-1]) if have.get(d, 0) < 288 and d != have.index[-1]]
    new = []
    for d in days:
        u = f"https://data.binance.vision/data/futures/um/daily/klines/{c}/5m/{c}-5m-{d:%Y-%m-%d}.zip"
        try:
            z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(u, timeout=60).read()))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            continue
        x = pd.read_csv(z.open(z.namelist()[0]), header=None, names=COLS)
        x = x[pd.to_numeric(x.open_time, errors="coerce").notna()].astype(float)
        x["t"] = pd.to_datetime(x.open_time.astype("int64"), unit="ms")
        new.append(x[k.columns])
    if new:
        k = pd.concat([k, *new]).drop_duplicates("t").sort_values("t")
        k.to_parquet(p)
    left = k.t.diff()
    print(f"{c:12} short days {len(days)} filled {len(new)} | biggest gap left {left.max()} | {k.t.iloc[0]:%Y-%m-%d}..{k.t.iloc[-1]:%Y-%m-%d}", flush=True)
# after a delisting the archive keeps flat bars without volume: cut them off
for c in json.loads((HERE / "universe.json").read_text()):
    p = HERE / "data" / f"{c}_k5.parquet"
    k = pd.read_parquet(p)
    end = k.t[k.volume > 0].max()
    if end < k.t.max():
        print(c, "cut after", end)
        k[k.t <= end].to_parquet(p)
