"""Exam coins: the 20 USDT perpetuals with the highest volume in December 2021, without the six used before.
Ranked on what was known then, so coins that collapsed or were delisted later stay in."""
import concurrent.futures as cf, io, json, pathlib, re, urllib.error, urllib.request, zipfile
import pandas as pd
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision?delimiter=/&prefix=data/futures/um/monthly/klines/"
OLD = {"BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT"}

def vol(s):
    u = f"https://data.binance.vision/data/futures/um/monthly/klines/{s}/1d/{s}-1d-2021-12.zip"
    try:
        z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(u, timeout=40).read()))
    except urllib.error.HTTPError:
        return s, 0, 0
    d = pd.read_csv(z.open(z.namelist()[0]), header=None)
    d = d[pd.to_numeric(d[0], errors="coerce").notna()]
    return s, float(d[7].astype(float).sum()), len(d)

names, marker = [], ""
while True:
    x = urllib.request.urlopen(S3 + (f"&marker={marker}" if marker else ""), timeout=40).read().decode()
    got = re.findall(r"<Prefix>data/futures/um/monthly/klines/([A-Z0-9]+USDT)/</Prefix>", x)
    names += got
    m = re.search(r"<NextMarker>(.*?)</NextMarker>", x)
    if not m:
        break
    marker = m.group(1)
with cf.ThreadPoolExecutor(32) as ex:
    r = sorted(ex.map(vol, sorted(set(names))), key=lambda a: -a[1])
print(len(names), "symbols,", sum(v > 0 for _, v, _ in r), "traded in 2021-12")
pick = [s for s, v, n in r if n == 31 and s not in OLD and s not in ("BTCDOMUSDT", "DEFIUSDT", "USDCUSDT")][:20]
pathlib.Path(__file__).with_name("universe.json").write_text(json.dumps(pick, indent=1))
print(pick)
