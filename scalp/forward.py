"""Forward log of the frozen BTC midday rule (plan: FORWARD.md). Reads public candles only, places no orders.
Every run adds the finished days that are not in the log yet, so a late or skipped run loses nothing.

Usage: python scalp/forward.py --out DIR [--start 2027-01-01] [--end YYYY-MM-DD] [--check]
"""
import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request
import zipfile

import numpy as np
import pandas as pd

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import scalp as S
from makers import run

FROZEN = {"scalp.py": "c00abc37092e536051b4a8ad6593263dd7ce77ef166eb359a0bb721648cbd269",
          "makers.py": "ebd311d6ecab5f2f52559c99569d9ca135a4c1570af43be1b8481e9ba2f66fcf"}  # sha256, LF line ends
K_, BACK, WAIT, HALF = 4., .5, 30, S.COST["BTC"] / 2
FILLS = (.002, .01, .03, .05)      # % the price must trade through the order; the first one is the frozen rule
WARM = 3                           # days read before each day: 72 half-lives of the volatility average
LOOKS = (100, 230, 460)
MAX_LAG = {"Binance": 4, "Vest": 10}
UTC = dt.timezone.utc
T_COLS = ["venue", "fill_need", "day", "fill_utc", "side", "order", "target", "how", "net_pct", "logged_at"]
D_COLS = ["venue", "day", "minutes", "midday_minutes", "trades", "logged_at"]
HOW = {0: "target", 1: "time", 2: "both sides"}


def get(url):
    """Body of the page, None when it does not exist."""
    for i in range(4):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
        except OSError as e:
            err = e
        time.sleep(3 * (i + 1))
    raise err


def sec(d):
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp())


def binance(d):
    raw = get(f"https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1m/BTCUSDT-1m-{d}.zip")
    if raw is None:
        return None
    z = zipfile.ZipFile(io.BytesIO(raw))
    x = pd.read_csv(z.open(z.namelist()[0]), header=None, dtype=str)
    x = x[x[0].str.isdigit()][[0, 1, 2, 3, 4, 5, 9]].astype(float)
    x.columns = "t o h l c v tbv".split()
    x["t"] = (x.t // (1e6 if x.t.iloc[0] > 1e14 else 1e3)).astype(np.int64)
    return x


def vest(d):
    """One UTC day of Vest's own BTC-PERP candles; Vest keeps about 30 days of them."""
    a, end, got = sec(d) * 1000, (sec(d) + 86400) * 1000, {}
    while True:                                                      # pages overlap: the API leaves out a candle not finished at endTime
        r = json.loads(get(f"https://api-gateway.hz.vestmarkets.com/v2/klines/history?symbol=BTC-PERP&interval=1m&limit=1000&endTime={end}"))
        r = {int(q[0]): [float(v) for v in q[1:6]] for q in (r["data"] if isinstance(r, dict) else r)}
        if not set(r) - set(got):
            break
        got |= r
        if min(r) <= a:
            break
        end = min(r) + 60000
        time.sleep(.2)
    got = {k // 1000: v for k, v in got.items() if a <= k < a + 86400000}
    x = pd.DataFrame([[k] + v for k, v in sorted(got.items())], columns="t o h l c v".split())
    x["tbv"] = 0.
    return x if len(x) else None


def midday_minutes(x, d):
    ny = pd.to_datetime(x.t, unit="s", utc=True).dt.tz_convert("America/New_York")
    return int(((ny.dt.hour >= 11) & (ny.dt.hour < 15) & (ny.dt.date == d)).sum())


def signals(venue, x, d):
    """Trades of New York day d with the study's own code; x also holds the warm-up days."""
    S.load = lambda *a: x
    with np.errstate(all="ignore"):
        K = S.Market("BTC", "")
    ny = pd.to_datetime(K.t, unit="s", utc=True).tz_convert("America/New_York")
    ok, rows = (K.sess == 3) & (np.asarray(ny.date) == d), []
    for need in FILLS:
        e, src, net, kind = run(K.o, K.h, K.l, K.c, K.t, K.s, ok, K_, BACK, WAIT, False, HALF, 0, need / 100)
        for f, i, r, q in zip(e, src, net, kind):
            w = K_ * K.s[i] * 5 ** .5
            buy = K.l[f] < K.c[i] * (1 - w) * (1 - need / 100)
            px = K.c[i] * (1 - w if buy else 1 + w)
            rows.append(dict(venue=venue, fill_need=need, day=str(d), fill_utc=dt.datetime.fromtimestamp(int(K.t[f]), UTC).strftime("%Y-%m-%d %H:%M"),
                             side="both" if q == 2 else "buy" if buy else "sell", order=round(px, 2), target=round(px + BACK * (K.c[i] - px), 2),
                             how=HOW[int(q)], net_pct=round(float(r), 5)))
    return rows


def update(venue, days, start, end, now, out):
    """Adds every finished day after the last logged one; stops at the first day that is not published yet."""
    fetch, seen, trades, new, note = {"Binance": binance, "Vest": vest}[venue], {}, [], [], ""
    done = days[days.venue == venue].day
    d = max(dt.date.fromisoformat(done.max()) + dt.timedelta(1), start) if len(done) else start
    try:
        while d <= end:
            for k in range(WARM, -1, -1):
                q = d - dt.timedelta(k)
                if q not in seen:
                    seen[q] = fetch(q)
            x = seen[d]
            if x is None:
                note = f"{d} 還沒公布"
                break
            mid = midday_minutes(x, d)
            if mid < 235 and (end - d).days < 3:                     # a gap may still be filled; after three days it is logged as it is
                note = f"{d} 中午只有 {mid}／240 分鐘，先不記"
                break
            both = pd.concat([seen[d - dt.timedelta(k)] for k in range(WARM, -1, -1) if seen[d - dt.timedelta(k)] is not None])
            r = signals(venue, both.sort_values("t").reset_index(drop=True), d) if len(both) > 2100 else []
            if len(both) <= 2100:
                note = f"{d} 之前的 K 線太少，沒有算訊號"
            trades += r
            new.append(dict(venue=venue, day=str(d), minutes=len(x), midday_minutes=mid, trades=sum(t["fill_need"] == FILLS[0] for t in r)))
            if venue == "Vest":                                      # Vest deletes these after a month
                (out / "vest").mkdir(exist_ok=True)
                body = x.drop(columns="tbv").to_csv(index=False, lineterminator="\n").encode()
                (out / "vest" / f"{d}.csv.gz").write_bytes(gzip.compress(body, mtime=0))
            d += dt.timedelta(1)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        note = f"{d} 讀取失敗：{type(e).__name__} {e}"[:200].replace("|", "/")
    return [t | {"logged_at": now} for t in trades], [t | {"logged_at": now} for t in new], note


def score(x):
    if not len(x):
        return dict(n=0, mean=np.nan, t=np.nan, win=np.nan)
    r, day = x.net_pct.to_numpy(float), pd.to_datetime(x.day).to_numpy()
    q = S.tstat(r, day)
    return q if len(r) >= 20 else q | {"t": np.nan, "win": float((r > 0).mean())}


def verdict(T):
    """Looks at exactly the first 100, 230 and 460 trades, so later trades cannot move an answer already given."""
    of = lambda venue, need: T[(T.venue == venue) & (T.fill_need == need)].sort_values("fill_utc")
    main = of("Binance", FILLS[0])
    for n in LOOKS:
        if len(main) < n:
            return f"未到判定點（第 {n} 筆，現在 {len(main)} 筆）"
        x = main.head(n)
        last, s = x.day.max(), score(x)
        if s["mean"] <= 0:
            return f"沒通過（第 {n} 筆時平均 {s['mean']:+.3f}%）"
        v, deep = (of(*k) for k in (("Vest", FILLS[0]), ("Binance", FILLS[1])))
        if n > LOOKS[0] and s["t"] >= 2 and score(v[v.day <= last])["mean"] > 0 and score(deep[deep.day <= last])["mean"] > 0:
            return f"通過（第 {n} 筆時平均 {s['mean']:+.3f}%，t {s['t']:.1f}）"
    return f"沒通過（到第 {LOOKS[-1]} 筆仍證據不足）"


def status(T, D, notes, start):
    f = lambda v, p: "–" if pd.isna(v) else p.format(v)
    out = ["# BTC 紐約中午限價反向單：往後記錄", "", f"第一個記錄日是 {start}。規則、記法和判定標準在 main 分支的 `scalp/FORWARD.md`。只記錄，不下單，不是交易建議。", "",
           f"**判定：{verdict(T)}**", "", "## 成績", "", "每筆已扣成本，不加槓桿。第一列是凍結的規則，也是判定用的那一列。", "",
           "| 價格來源 | 要穿過掛單多少才算成交 | 筆數 | 每筆 | 勝率 | t | 合計 | 最差一筆 |", "|---|---|---|---|---|---|---|---|"]
    for v in MAX_LAG:
        for need in FILLS:
            x = T[(T.venue == v) & (T.fill_need == need)]
            s = score(x)
            out.append(f"| {v} | {need}% | {s['n']} | {f(s['mean'], '{:+.3f}%')} | {f(s['win'] * 100, '{:.0f}%')} | {f(s['t'], '{:.1f}')} | "
                       f"{f(x.net_pct.sum() if len(x) else np.nan, '{:+.2f}%')} | {f(x.net_pct.min() if len(x) else np.nan, '{:+.2f}%')} |")
    out += ["", "## 資料", "", "| 價格來源 | 記錄到 | 天數 | 中午缺的分鐘 | 備註 |", "|---|---|---|---|---|"]
    for v in MAX_LAG:
        x = D[D.venue == v]
        out.append(f"| {v} | {x.day.max() if len(x) else '還沒有'} | {len(x)} | {int((240 - x.midday_minutes).sum())} | {notes.get(v) or ''} |")
    out += ["", "## 最近 40 筆（凍結的規則）", "", "| 成交 UTC | 來源 | 方向 | 掛單價 | 停利價 | 出場 | 結果 | 記錄時間 |", "|---|---|---|---|---|---|---|---|"]
    x = T[T.fill_need == FILLS[0]].sort_values(["fill_utc", "venue"], ascending=False).head(40)
    for r in x.itertuples():
        out.append(f"| {r.fill_utc} | {r.venue} | {dict(buy='買', sell='賣', both='兩邊')[r.side]} | {r.order:.1f} | {r.target:.1f} | "
                   f"{ {'target': '停利', 'time': '到期', 'both sides': '兩邊都成交'}[r.how]} | {r.net_pct:+.3f}% | {r.logged_at} |")
    if x.empty:
        out.append("| 還沒有訊號 | | | | | | | |")
    return "\n".join(out) + "\n"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--start", default="2027-01-01")
    p.add_argument("--end", default="", help="tests only")
    p.add_argument("--check", action="store_true", help="fail when a source has fallen behind; changes nothing")
    a = p.parse_args()
    out, now = pathlib.Path(a.out), dt.datetime.now(UTC)
    start = dt.date.fromisoformat(a.start)
    read = lambda f, cols: pd.read_csv(out / f) if (out / f).exists() else pd.DataFrame(columns=cols)
    T, D = read("trades.csv", T_COLS), read("days.csv", D_COLS)
    if a.check:
        bad = []
        for v, lag in MAX_LAG.items():
            x = D[D.venue == v].day
            last = dt.date.fromisoformat(x.max()) if len(x) else start - dt.timedelta(1)
            print(v, "logged to", last)
            if (now.date() - last).days > lag:
                bad.append(f"{v} is more than {lag} days behind (last {last})")
        sys.exit("; ".join(bad) or 0)
    for name, want in FROZEN.items():
        if hashlib.sha256((HERE / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != want:
            sys.exit(f"{name} has changed: the rule of the forward test is frozen")
    out.mkdir(parents=True, exist_ok=True)
    end = dt.date.fromisoformat(a.end) if a.end else (now - dt.timedelta(minutes=10)).date() - dt.timedelta(1)
    stamp, notes = now.strftime("%Y-%m-%d %H:%M"), {}
    for v in MAX_LAG:
        t, d, notes[v] = update(v, D, start, end, stamp, out)
        T = pd.DataFrame(T.to_dict("records") + t, columns=T_COLS)   # rows are only ever added
        D = pd.DataFrame(D.to_dict("records") + d, columns=D_COLS)
        print(v, "new days", len(d), "| new trades", sum(x["fill_need"] == FILLS[0] for x in t), "|", notes[v] or "up to date")
    T.to_csv(out / "trades.csv", index=False, lineterminator="\n")
    D.to_csv(out / "days.csv", index=False, lineterminator="\n")
    (out / "STATUS.md").write_text(status(T, D, notes, start), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
