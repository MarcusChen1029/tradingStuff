"""The owner's intraday trend pullback (SPEC.md). Usage: python backtest.py [fetch]"""
import json, pathlib, sys
import numpy as np, pandas as pd
HERE = pathlib.Path(__file__).parent
sys.path[:0] = [str(HERE.parent / "snr-backtest"), str(HERE.parent / "candle-stats")]
import importlib.util
_s = importlib.util.spec_from_file_location("snr", HERE.parent / "snr-backtest" / "backtest.py")
snr = importlib.util.module_from_spec(_s); sys.modules["snr"] = snr; _s.loader.exec_module(snr)
DATA, MARKETS = HERE / "data", dict(XAU="黃金", SPY="SPY", QQQ="QQQ（那斯達克）", CL="WTI 原油")
MAKER, TAKER, SLIP, M15 = 0.0002, 0.0005, 0.0001, 900_000

def fetch_all():
    import fetch
    fetch.DATA = DATA
    inst = {d["instId"]: d for d in fetch.get("https://www.okx.com/api/v5/public/instruments?instType=SWAP")["data"]}
    for m in MARKETS:
        fetch.okx({"id": m, "okx": f"{m}-USDT-SWAP"}, 5, 730, int(inst[f"{m}-USDT-SWAP"]["listTime"]))

def load(m):
    d = pd.read_csv(DATA / f"{m}_5m.csv").sort_values("ts")
    d.index = pd.to_datetime(d.ts, unit="ms")
    ny = d.index.tz_localize("UTC").tz_convert("America/New_York")
    s = ny.tz_localize(None) + pd.Timedelta(hours=6)
    d["session"], d["hour"] = s.normalize(), ny.hour
    return d[(s.dayofweek < 5) & (ny.hour != 17)]          # Sunday 18:00 to Friday 17:00 New York, without the daily break

def group(d, rule):
    return d.groupby(d.index.floor(rule)).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), session=("session", "first"), hour=("hour", "first"))

def bias(d, rule):
    """At each session start: +1 up, -1 down, 0 range, and where the open lies in the last leg (0 = low, 1 = high)."""
    b = group(d, rule)
    end = b.index + pd.Timedelta(rule)
    h, l, c = b.high.to_numpy(), b.low.to_numpy(), b.close.to_numpy()
    sw = [(i + 2, 1, h[i]) for i in range(2, len(b) - 2) if h[i] == h[i - 2:i + 3].max()] + [(i + 2, -1, l[i]) for i in range(2, len(b) - 2) if l[i] == l[i - 2:i + 3].min()]
    sw.sort()
    out, H, L, k = {}, [], [], 0
    first = d.groupby("session").open.first(); start = d.groupby("session").apply(lambda x: x.index[0], include_groups=False)
    for s in first.index:
        last = end.searchsorted(start[s], side="right") - 1        # last bar finished before the open
        while k < len(sw) and sw[k][0] <= last:
            (H if sw[k][1] > 0 else L).append(sw[k][2]); k += 1
        side, loc = 0, np.nan
        if len(H) > 1 and len(L) > 1:
            side = 1 if H[-1] > H[-2] and L[-1] > L[-2] else -1 if H[-1] < H[-2] and L[-1] < L[-2] else 0
            if side > 0 and c[last] < L[-1] or side < 0 and c[last] > H[-1]:
                side = 0
            loc = (first[s] - L[-1]) / (H[-1] - L[-1]) if H[-1] > L[-1] else np.nan
        out[s] = (side, loc)
    return out

def run(d, htf="4h", k=3.0, entry="snr", seed=0, stop_at="leg", min_rr=0.0, manage=False):
    """All trades. kind: with = along the higher timeframe, against = pullback day, range = not traded by the rules.
    stop_at: leg = the day's low, h1 / m15 = beyond the next SNR level. manage = his hours, break-even and days off (SPEC.md, version 2)."""
    b = group(d, "15min")
    a = np.column_stack([b.index.astype("datetime64[ms]").astype(np.int64), b[["open", "high", "low", "close"]]]).astype(float)
    atr, (price, side, born, touched) = snr.atr(a), snr.levels(a, True)
    order = np.argsort(born, kind="stable"); price, side, born, touched = (x[order] for x in (price, side, born, touched))
    bi, rng = bias(d, htf), np.random.default_rng(seed)
    H, L, C, hr = b.high.to_numpy(), b.low.to_numpy(), b.close.to_numpy(), b.hour.to_numpy()
    o5, h5, l5, c5, t5 = (d[x].to_numpy(float) for x in ("open", "high", "low", "close", "ts"))
    pos5 = d.index.floor("15min")
    beg, fin = pos5.searchsorted(b.index, side="left"), pos5.searchsorted(b.index, side="right")
    if stop_at == "h1":
        g = group(d, "1h"); q = np.column_stack([np.zeros(len(g)), g[["open", "high", "low", "close"]]]).astype(float)
        p2, s2, n2, _ = snr.levels(q, False)
        n2 = a[:, 0].searchsorted(g.index.astype("datetime64[ms]").astype(np.int64).to_numpy()[n2] + 3_600_000 - M15)   # first 15m bar whose close is at or after the level's
        age = 460                                                    # 5 trading days of 23 hours
    else:
        p2, s2, n2, age = price, side, born, 300
    uh = b.index.hour.to_numpy()
    def stop_for(px, sd, i, lo, hi):
        if stop_at != "leg":
            near = p2[(s2 == sd) & (n2 <= i) & (n2 > i - age) & (sd * (px - p2) > 0.25 * atr[i])]
            if len(near): return near.max() - 0.1 * atr[i] if sd > 0 else near.min() + 0.1 * atr[i]
        pad = 0.1 * atr[i] if manage or stop_at != "leg" else 0
        return lo - pad if sd > 0 else hi + pad
    out = []
    for s, idx in b.groupby("session").indices.items():
        tr_side, loc = bi[s]
        u, p, stop, target, sd, trade = rng.random(), None, 0, 0, 0, None
        i0, last5, count = idx[0], fin[idx[-1]] - 1, 0
        day = s.date()
        off = manage and (day in snr.HOLIDAYS or (day.weekday() == 4 and day.day <= 7))
        ev = set(snr.events(day)) if manage else set()
        quiet = ev | {e - M15 for e in ev}
        for i in idx:
            if manage and (a[i, 0] in quiet or 16 <= uh[i] < 22): p = None
            for j in range(beg[i], fin[i]):
                if trade is None and p is not None and (l5[j] <= p if sd > 0 else h5[j] >= p):
                    px = min(p, o5[j]) if sd > 0 else max(p, o5[j])
                    if sd * (px - stop) > 0:
                        trade = dict(session=s, side=sd, entry=px, stop=stop, stop0=stop, target=target, t=t5[j], kind="range" if not tr_side else "with" if sd == tr_side else "against", loc=loc, new=True)
                        count += 1
                    p = None
                if trade:
                    q = trade["side"]
                    if manage and 16 <= uh[i] < 22:                  # 00:00 Taiwan
                        x, how = o5[j], "time"
                    elif (l5[j] <= trade["stop"]) if q > 0 else (h5[j] >= trade["stop"]):
                        x, how = trade["stop"], "stop" if trade["stop"] == trade["stop0"] else "be"
                        if not trade["new"]: x = min(x, o5[j]) if q > 0 else max(x, o5[j])
                    elif not trade["new"] and ((h5[j] >= trade["target"]) if q > 0 else (l5[j] <= trade["target"])):
                        x, how = trade["target"], "target"
                    elif j == last5:
                        x, how = c5[j], "time"
                    elif j == fin[i] - 1 and a[i, 0] + M15 in ev:    # the candle before London, New York, FOMC
                        if q * (c5[j] - trade["entry"]) > 0:
                            trade["stop"], trade["new"] = trade["entry"], False; continue
                        x, how = c5[j], "event"
                    else:
                        trade["new"] = False; continue
                    risk = q * (trade["entry"] - trade["stop0"])
                    cost = trade["entry"] * MAKER + x * (MAKER if how == "target" else TAKER + SLIP)
                    trade |= dict(exit=x, how=how, t_out=t5[j], rr=q * (trade["target"] - trade["entry"]) / risk, gross=q * (x - trade["entry"]) / risk, cost=cost / risk)
                    trade["net"] = trade["gross"] - trade["cost"]
                    out.append(trade); trade = None
            p = None
            if manage and (off or count >= 2 or uh[i] >= 16): continue
            if trade or hr[i] in (15, 16) or (hr[i] == 14 and b.index[i].minute == 45):
                continue
            hh, ll = H[i0:i + 1], L[i0:i + 1]
            ih, il, hi, lo = hh.argmax(), ll.argmin(), hh.max(), ll.min()
            if ih == il or hi - lo < k * atr[i]:
                continue
            sd = 1 if il < ih else -1
            # rules 3-5: which side may trade today; "range" days are kept apart for the comparison
            if tr_side and sd != tr_side and not (loc > 0.5 if tr_side > 0 else loc < 0.5):
                continue
            mid = (hi + lo) / 2
            z0, z1 = (lo, min(mid, C[i])) if sd > 0 else (max(mid, C[i]), hi)
            if entry == "random":
                p = lo + u * (mid - lo) if sd > 0 else hi - u * (hi - mid)
                cand = [p] if z0 < p < z1 else []
            else:
                n = np.searchsorted(born, i, side="right"); m = max(0, n - 4000)
                ok = (side[m:n] == sd) & (touched[m:n] > i) & (price[m:n] > z0) & (price[m:n] < z1)
                cand = np.unique(price[m:n][ok])[::-sd]              # nearest first
            p, target = None, hi if sd > 0 else lo
            for px in cand:
                stop = stop_for(px, sd, i, lo, hi)
                if sd * (px - stop) > 0 and sd * (target - px) >= min_rr * sd * (px - stop):
                    p = px; break
    return pd.DataFrame(out).drop(columns="new") if out else pd.DataFrame()

def stat(t):
    if len(t) < 2: return dict(n=len(t))
    w = t.how.eq("target").sum(); s = t.how.eq("stop").sum()
    se = t.net.std() / len(t) ** 0.5
    e = t.net.cumsum()
    return dict(n=len(t), win=(t.net > 0).mean() * 100, hit=w / max(1, w + s) * 100, rr=t.rr.median(), gross=t.gross.mean(), cost=t.cost.mean(), net=t.net.mean(), se=se, t=t.net.mean() / se, total=t.net.sum(),
                dd=(e - e.cummax().clip(lower=0)).min(), h1=t.net[:len(t) // 2].mean(), h2=t.net[len(t) // 2:].mean())

def line(k, d):
    return k + (f" n{d['n']}" if "t" not in d else f" n{d['n']:4d} win{d['win']:3.0f}% RR{d['rr']:.2f} gross{d['gross']:+.3f} cost{d['cost']:.3f} net{d['net']:+.3f}+-{d['se']:.3f} t{d['t']:+.2f} total{d['total']:+7.1f}R dd{d['dd']:6.1f} halves{d['h1']:+.2f}{d['h2']:+.2f}")

if __name__ == "__main__":
    if sys.argv[1:] == ["fetch"]:
        DATA.mkdir(exist_ok=True); sys.exit(fetch_all())
    res = {}
    for m in MARKETS:
        d = load(m)
        print(f"\n{m}: {d.session.iloc[0]:%Y-%m-%d} to {d.session.iloc[-1]:%Y-%m-%d}, {d.session.nunique()} days")
        for htf, k in (("4h", 3.0), ("1h", 3.0), ("4h", 5.0), ("1h", 5.0)):
            t = run(d, htf, k)
            if (htf, k) == ("4h", 3.0):
                t.to_csv(DATA / f"trades_{m}.csv", index=False)
                sides = pd.Series([v[0] for v in bias(d, htf).values()]).value_counts().to_dict()
                print("days up/down/range", sides.get(1, 0), sides.get(-1, 0), sides.get(0, 0))
            r = t[t.kind != "range"]
            rows = {"rules": r, "with trend": t[t.kind == "with"], "pullback day": t[t.kind == "against"], "range days": t[t.kind == "range"]}
            for nm, x in rows.items():
                if nm == "rules" or (htf, k) == ("4h", 3.0):
                    res[f"{m} {htf} {k:g} {nm}"] = stat(x); print(line(f"{htf} K{k:g} {nm:13}", stat(x)))
            if (htf, k) == ("4h", 3.0):
                z = [run(d, htf, k, "random", s) for s in range(5)]
                z = [stat(x[x.kind != "range"]) for x in z]
                res[f"{m} random"] = {q: float(np.mean([y[q] for y in z])) for q in ("n", "win", "rr", "gross", "cost", "net")}
                print("random level   ", {q: round(v, 3) for q, v in res[f"{m} random"].items()})
    (HERE / "results.json").write_text(json.dumps(res, indent=1, default=float))
