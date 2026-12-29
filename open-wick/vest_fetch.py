"""Vest Markets 1-minute quote candles, 09:00-11:15 New York -> data/vest/<symbol>.npz. Public endpoint, about 170 requests a minute."""
import sys, json, time, datetime as dt, numpy as np, requests
import fetch as F
G = "https://api-gateway.hz.vestmarkets.com"; S = requests.Session(); OUT = F.DATA / "vest"; OUT.mkdir(exist_ok=True)
FIRST = ["NBIS", "CRWV", "IREN", "NVDA", "TSLA", "NDX", "SPX", "QQQ", "SPY"]

def get(path, **p):
    for i in range(8):
        try:
            r = S.get(G + path, params=p, timeout=30)
            if r.status_code == 200: time.sleep(.2); return r.json()
        except requests.RequestException: pass
        time.sleep(3 * (i + 1))
    raise RuntimeError(f"{path} {p}")

def page(sym, end):
    j = get("/v2/klines/history", symbol=sym, interval="1m", endTime=end); return j if isinstance(j, list) else j["data"]

if __name__ == "__main__":
    info = [x for x in get("/v3/exchangeInfo")["symbols"] if x["base"].split("-")[0] in FIRST]
    info.sort(key=lambda x: FIRST.index(x["base"].split("-")[0]) if x["base"].split("-")[0] in FIRST else 99)
    days = [d for i in range(560) for d in [dt.date(2026, 12, 28) - dt.timedelta(i)] if d.weekday() < 5 and d not in F.HOL]
    for x in info:
        s = x["symbol"]; f = OUT / f"{s}.npz"
        if f.exists(): continue
        got, miss = {}, 0
        for d in days:
            a, b = F.ms(d, 9, 0), F.ms(d, 11, 15)
            k = [r for r in page(s, b) if a <= r[0] < b]; miss = 0 if k else miss + 1
            for r in k: got[r[0]] = [float(v) for v in r[1:6]]
            if miss >= 8: break
        if got:
            t = np.array(sorted(got)); np.savez_compressed(f, ts=t, x=np.array([got[i] for i in t]))
            print(s, x["asset"], len(got), "candles", dt.datetime.fromtimestamp(t[0] / 1e3).date(), flush=True)
        else: print(s, "nothing", flush=True)
