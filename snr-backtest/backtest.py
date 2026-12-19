"""Backtest of the 叮懶SNR trend-pullback rules in SPEC.md. Research only, not advice.

python backtest.py            all variants on the OKX 5m files, summary table + results.json
python backtest.py --check    trades on the days he showed in his videos (Yahoo CME futures)

Results are in R (1 R = the distance from entry to stop, sized to USD 500), after costs.
Within a candle the stop is taken before the target (pessimistic order).
"""
import argparse
import csv
import itertools
import json
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

HERE = Path(__file__).parent
DATA = HERE / "data"
NY, LDN, TPE = ZoneInfo("America/New_York"), ZoneInfo("Europe/London"), ZoneInfo("Asia/Taipei")
M15 = 900_000

# micro futures he trades: tick size, USD per point
SPECS = {"XAU": (0.1, 10.0), "GC": (0.1, 10.0), "US100": (0.25, 2.0), "NQ": (0.25, 2.0),
         "CL": (0.01, 100.0)}
RISK_USD, FEE_PER_CONTRACT = 500.0, 1.5

HOLIDAYS = {date.fromisoformat(d) for d in (
    "2025-01-01 2025-01-09 2025-01-20 2025-02-17 2025-04-18 2025-05-26 2025-06-19 2025-07-04 "
    "2025-09-01 2025-11-27 2025-12-25 2026-01-01 2026-01-19 2026-02-16 2026-04-03 2026-05-25 "
    "2026-06-19 2026-07-03 2026-09-07 2026-11-26 2026-12-25").split()}
FOMC = {date.fromisoformat(d) for d in (
    "2025-01-29 2025-03-19 2025-05-07 2025-06-18 2025-07-30 2025-09-17 2025-10-29 2025-12-10 "
    "2026-01-28 2026-03-18 2026-04-29 2026-06-17 2026-07-29 2026-09-16 2026-10-28 2026-12-09").split()}


@dataclass(frozen=True)
class Rules:
    k_atr: float = 3.0          # rule 6: the day's move must be at least k x ATR(14, 15m)
    fib: float = 0.5            # rule 7: entry level inside [low, low + fib x move]
    flip: bool = True           # rule 4
    stop: str = "leg"           # rule 9: "leg" = beyond the day's low (the leg start); "h1" = beyond the
                                # next 1-hour level; "m15" = beyond the next 15-minute level
    through: bool = False       # rule 8: fill needs a tick through the level
    min_rr: float = 1.0         # rule 11
    be: bool = True             # rule 12
    news830: bool = False       # rule 12: treat 08:30 New York every day as news
    cost: float = 1.0           # rule 17: cost multiplier
    entry: str = "snr"          # "snr" = his levels; "random" = a random price in the same zone (baseline)
    seed: int = 0               # for the random baseline


def load(path):
    with open(path) as f:
        r = csv.reader(f)
        next(r)
        a = np.array([[float(x) for x in row[:5]] for row in r])
    return a[np.argsort(a[:, 0])]


def to_15m(a):
    """5m rows -> 15m candles [ts, o, h, l, c]."""
    k = (a[:, 0] // M15).astype(np.int64)
    cut = np.flatnonzero(np.diff(k)) + 1
    start, end = np.r_[0, cut], np.r_[cut, len(a)]
    return np.column_stack([k[start] * M15, a[start, 1], np.maximum.reduceat(a[:, 2], start),
                            np.minimum.reduceat(a[:, 3], start), a[end - 1, 4]])


def to_1h(b):
    """15m candles -> 1h candles."""
    k = (b[:, 0] // 3_600_000).astype(np.int64)
    cut = np.flatnonzero(np.diff(k)) + 1
    start, end = np.r_[0, cut], np.r_[cut, len(b)]
    return np.column_stack([k[start] * 3_600_000, b[start, 1], np.maximum.reduceat(b[:, 2], start),
                            np.minimum.reduceat(b[:, 3], start), b[end - 1, 4]])


def utc(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc)


def clock(ms):
    """Session facts for one candle open time."""
    t = utc(ms)
    ny = t.astimezone(NY)
    session = (ny + timedelta(hours=6)).date()          # CME day: 18:00 New York starts the next day
    tw = t.astimezone(TPE)
    open_ = ny.weekday() < 5 and not (17 <= ny.hour < 18) or (ny.weekday() == 6 and ny.hour >= 18)
    if ny.weekday() == 4 and ny.hour >= 17:
        open_ = False
    return session, tw.hour, open_


def events(day):
    """UTC ms of break-even moments in a CME session day: London 08:00, New York 09:30, FOMC 14:00."""
    out = []
    for tz, h, m in ((LDN, 8, 0), (NY, 9, 30)):
        out.append(int(datetime(day.year, day.month, day.day, h, m, tzinfo=tz).timestamp() * 1000))
    if day in FOMC:
        out.append(int(datetime(day.year, day.month, day.day, 14, 0, tzinfo=NY).timestamp() * 1000))
    return out


def atr(b, n=14):
    tr = np.maximum(b[1:, 2], b[:-1, 4]) - np.minimum(b[1:, 3], b[:-1, 4])
    tr = np.r_[b[0, 2] - b[0, 3], tr]
    out = np.convolve(tr, np.ones(n) / n)[:len(tr)]
    out[:n] = tr[:n].mean()
    return out


def levels(b, flip):
    """SNR levels. Returns arrays price, side (+1 support, -1 resistance), born (index from which it
    exists) and touched (first later index whose wick reaches it; len(b) if never)."""
    o, h, l, c = b[:, 1], b[:, 2], b[:, 3], b[:, 4]
    n = len(b)
    out = []
    bear, bull = c < o, c > o
    for i in range(n - 1):
        if bear[i] and bull[i + 1]:
            out.append((c[i], 1, i + 1))                # V: bearish then bullish -> support
        elif bull[i] and bear[i + 1]:
            out.append((c[i], -1, i + 1))               # A: bullish then bearish -> resistance
    if flip:
        extra = []
        for p, s, born in out:
            for j in range(born + 1, min(born + 400, n)):      # a body close through it within ~4 days
                if (s == -1 and c[j] > p and o[j] < c[j]) or (s == 1 and c[j] < p and o[j] > c[j]):
                    extra.append((p, -s, j))
                    break
        out += extra
    price = np.array([x[0] for x in out])
    side = np.array([x[1] for x in out])
    born = np.array([x[2] for x in out])
    touched = np.full(len(out), n)
    for m, (p, s, bi) in enumerate(out):
        j = bi + 1
        while j < n:
            if (s == 1 and l[j] <= p) or (s == -1 and h[j] >= p):
                touched[m] = j
                break
            j += 1
    return price, side, born, touched


def simulate(b, mkt, R, lv=None):
    """All trades of one market under rules R."""
    tick, pv = SPECS[mkt]
    ts, o, h, l, c = (b[:, i] for i in range(5))
    n = len(b)
    a = atr(b)
    if lv is None:
        lv = levels(b, R.flip)
    price, side, born, touched = lv
    hb = to_1h(b)
    h1p, h1s, h1b_i, _ = levels(hb, False)
    h1b = hb[h1b_i, 0] + 3_600_000           # usable once the second candle of the pair has closed
    info = [clock(t) for t in ts]
    sess = np.array([x[0].toordinal() for x in info])
    twh = np.array([x[1] for x in info])
    opened = np.array([x[2] for x in info])
    rng = np.random.default_rng(R.seed)
    trades = []
    pos = None                       # open trade
    order = None                     # pending limit for the next candle
    day, s0, count, ev, quiet = None, 0, 0, set(), set()
    lo_i = hi_i = 0
    for k in range(n):
        if sess[k] != day:           # a new CME session day
            day, s0, count, order = sess[k], k, 0, None
            d = date.fromordinal(int(day))
            skip = d in HOLIDAYS or (d.weekday() == 4 and d.day <= 7) or d.weekday() >= 5
            ev = set(events(d))
            if R.news830:
                ev.add(int(datetime(d.year, d.month, d.day, 8, 30, tzinfo=NY).timestamp() * 1000))
            quiet = {e - M15 for e in ev} | ev            # no fills in the candle before and at an event
            lo_i = hi_i = k
        # 1) a pending order fills in this candle?
        if order is not None and pos is None:
            px, sd, stop, tgt = order
            if not opened[k] or ts[k] in quiet or not 8 <= twh[k] <= 23:
                order = None
            else:
                gap = tick if R.through else 0.0
                hit = l[k] <= px - gap if sd > 0 else h[k] >= px + gap
                if hit:
                    pos = dict(sd=sd, entry=px, stop=stop, stop0=stop, tgt=tgt, risk=abs(px - stop), t=ts[k], k=k)
                    count += 1
                order = None
        # 2) manage the open trade in this candle
        if pos is not None:
            sd = pos["sd"]
            exit_px, why = None, None
            if twh[k] == 0 or not opened[k]:                       # 00:00 Taiwan: close at the open
                exit_px, why = o[k], "late"
            elif (l[k] <= pos["stop"] if sd > 0 else h[k] >= pos["stop"]):
                exit_px = pos["stop"]
                why = "be" if pos["stop"] == pos["entry"] else "stop"
            elif k > pos["k"] and (h[k] >= pos["tgt"] if sd > 0 else l[k] <= pos["tgt"]):
                exit_px, why = pos["tgt"], "target"
            elif R.be and ts[k] + M15 in ev:                       # the candle before an event closes
                if sd * (c[k] - pos["entry"]) > 0:
                    pos["stop"] = pos["entry"]
                else:
                    exit_px, why = c[k], "event"
            if exit_px is not None:
                contracts = max(1, int(RISK_USD // (pos["risk"] * pv)))
                gross = sd * (exit_px - pos["entry"]) * pv * contracts
                slip = 0 if why == "target" else tick * pv * contracts
                cost = R.cost * (slip + FEE_PER_CONTRACT * contracts)
                trades.append(dict(t=int(pos["t"]), exit=int(ts[k]), sd=sd, entry=pos["entry"],
                                   stop=pos["stop0"], tgt=pos["tgt"], exit_px=float(exit_px), why=why,
                                   rr=abs(pos["tgt"] - pos["entry"]) / pos["risk"],
                                   r=(gross - cost) / (pos["risk"] * pv * contracts),
                                   r_gross=gross / (pos["risk"] * pv * contracts),
                                   usd=gross - cost, contracts=contracts, day=int(day)))
                pos = None
        # 3) place an order for the next candle (decided at this candle's close)
        if opened[k]:                # the day's low and high so far
            if l[k] <= l[lo_i]:
                lo_i = k
            if h[k] >= h[hi_i]:
                hi_i = k
        if pos is not None or skip or count >= 2 or not opened[k] or not 8 <= twh[k] <= 23:
            continue
        L, H = l[lo_i], h[hi_i]
        move = H - L
        if move < R.k_atr * a[k] or hi_i == lo_i:
            continue
        sd = 1 if hi_i > lo_i else -1
        leg0 = min(lo_i, hi_i)
        if sd > 0:
            zlo, zhi = L, L + R.fib * move
        else:
            zlo, zhi = H - R.fib * move, H
        buf = 0.1 * a[k]
        if R.entry == "random":      # baseline: any price in the same zone, no SNR level
            top = min(zhi, c[k]) if sd > 0 else max(zlo, c[k])
            if (sd > 0 and top <= zlo) or (sd < 0 and top >= zhi):
                continue
            px = rng.uniform(zlo, top) if sd > 0 else rng.uniform(top, zhi)
        else:
            ok = ((side == sd) & (born <= k) & (touched > k) & (born > leg0)
                  & (price >= zlo) & (price <= zhi) & ((price < c[k]) if sd > 0 else (price > c[k])))
            if not ok.any():
                continue
            cand = price[ok]
            px = cand.max() if sd > 0 else cand.min()   # the nearest one: he moves the order up
        stop = L - buf if sd > 0 else H + buf
        if R.stop != "leg":
            if R.stop == "h1":
                p2, s2, b2 = h1p, h1s, h1b
                live = (b2 <= ts[k]) & (b2 > ts[k] - 5 * 86400_000)
            else:
                p2, s2, b2 = price, side, born
                live = (b2 <= k) & (b2 > k - 300)
            near = (s2 == sd) & live & ((p2 < px - 0.25 * a[k]) if sd > 0 else (p2 > px + 0.25 * a[k]))
            if near.any():
                stop = (p2[near].max() - buf) if sd > 0 else (p2[near].min() + buf)
        tgt = H if sd > 0 else L
        risk = abs(px - stop)
        if risk <= 0 or abs(tgt - px) / risk < R.min_rr or risk * pv > RISK_USD:
            continue
        order = (px, sd, stop, tgt)
    return trades


def summary(tr, days):
    if not tr:
        return dict(n=0)
    r = np.array([t["r"] for t in tr])
    why = [t["why"] for t in tr]
    d = np.array([t["day"] for t in tr])
    u = np.unique(d)
    per_day = np.array([r[d == x].sum() for x in u])
    se = per_day.std(ddof=1) * np.sqrt(len(u)) / len(r) if len(u) > 1 else float("nan")
    streak = best = 0
    for t in tr:                         # a break-even scratch neither extends nor ends a losing run
        if t["why"] == "be":
            continue
        streak = streak + 1 if t["r_gross"] < 0 else 0
        best = max(best, streak)
    decided = [w for w in why if w in ("target", "stop")]
    return dict(n=len(r), per_week=round(len(r) / days * 5, 2),
                no_loss=round(float(np.mean([t["r_gross"] >= 0 for t in tr])), 3),
                prop_pass=prop_pass(r),
                target=round(why.count("target") / len(r), 3),
                win_decided=round(decided.count("target") / len(decided), 3) if decided else None,
                be=round(why.count("be") / len(r), 3), other=round(sum(w in ("late", "event") for w in why) / len(r), 3),
                rr=round(float(np.median([t["rr"] for t in tr])), 2),
                avg_r=round(float(r.mean()), 3), se=round(float(se), 3),
                avg_r_gross=round(float(np.mean([t["r_gross"] for t in tr])), 3),
                total_r=round(float(r.sum()), 1), usd=round(float(sum(t["usd"] for t in tr))),
                max_losing_streak=best)


def prop_pass(r, target=6.0, limit=4.0, tries=20000, seed=1):
    """Chance a 50K challenge passes: +3000 USD (6 R at 500 a trade) before -2000 USD (4 R),
    drawdown measured from the highest balance (trailing), trades drawn at random from r."""
    rng = np.random.default_rng(seed)
    passed = 0
    for _ in range(tries):
        bal = peak = 0.0
        for _ in range(500):
            bal += r[rng.integers(len(r))]
            peak = max(peak, bal)
            if bal >= target:
                passed += 1
                break
            if peak - bal >= limit:
                break
    return round(passed / tries, 3)


def days_of(b):
    """CME weekday sessions in the data (OKX also has weekend candles, which are not counted)."""
    return len({s for s, _, op in (clock(t) for t in b[::4, 0]) if op and s.weekday() < 5})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.check:
        return check()
    markets = {m: to_15m(load(DATA / f"{m}_5m.csv")) for m in ("XAU", "CL", "US100")}
    base = Rules()
    grid = [base] + [replace(base, **{f: v}) for f, vs in (
        ("k_atr", (2.0, 4.0)), ("fib", (0.382,)), ("flip", (False,)), ("stop", ("h1", "m15")),
        ("through", (True,)), ("min_rr", (0.5,)), ("be", (False,)), ("news830", (True,)),
        ("cost", (0.0, 2.0))) for v in vs] + [replace(base, entry="random", seed=s) for s in range(5)]
    out = {}
    cache = {}
    for m, b in markets.items():
        days = days_of(b)
        for R in grid:
            key = (m, R.flip)
            if key not in cache:
                cache[key] = levels(b, R.flip)
            tr = simulate(b, m, R, cache[key])
            name = "base" if R == base else ", ".join(f"{k}={v}" for k, v in vars(R).items() if getattr(base, k) != v)
            s = summary(tr, days)
            out.setdefault(m, {})[name] = s
            print(f"{m:<6}{name:<22} n={s.get('n'):>4} /wk={s.get('per_week')} noloss={s.get('no_loss')} "
                  f"pass={s.get('prop_pass')} target={s.get('target')} "
                  f"win(decided)={s.get('win_decided')} be={s.get('be')} rr={s.get('rr')} avgR={s.get('avg_r')}±{s.get('se')} "
                  f"gross={s.get('avg_r_gross')} totalR={s.get('total_r')} usd={s.get('usd')} "
                  f"streak={s.get('max_losing_streak')}", flush=True)
            if name == "base":
                (HERE / f"trades_{m}.json").write_text(json.dumps(tr, indent=0))
        # the base rules by half, to see if one stretch carries the result
        tr = json.loads((HERE / f"trades_{m}.json").read_text())
        mid = b[len(b) // 2, 0]
        for half, sel in (("first half", [t for t in tr if t["t"] < mid]), ("second half", [t for t in tr if t["t"] >= mid])):
            s = summary(sel, days / 2)
            out[m][f"base, {half}"] = s
            print(f"{m:<6}{'base, ' + half:<22} n={s.get('n')} win(decided)={s.get('win_decided')} avgR={s.get('avg_r')}±{s.get('se')}")
    span = {m: [utc(b[0, 0]).date().isoformat(), utc(b[-1, 0]).date().isoformat()] for m, b in markets.items()}
    (HERE / "results.json").write_text(json.dumps(dict(span=span, results=out), indent=1, ensure_ascii=False))


# days (Taiwan dates) on which he showed a trade of this market in a video, with what he did
HIS = {
    "GC": {"10-08": "long ~4125, stopped (XAUUSD)", "10-19": "~4193, +$882 (MGC)", "11-02": "long 3906.8 / stop 3890.9 / tp 3929.9, win",
           "11-10": "short in premium, tp day low, win", "11-17": "long 20:15, BE at news", "11-24": "long, +$317",
           "12-02": "short, loss", "12-03": "short RR 1.58, win", "12-04": "long, win", "12-10": "long limit filled 02:00, -$543",
           "12-11": "short RR ~1, out at entry before CPI", "09-30": "short ~4178, RR ~3, win (XAUUSD)"},
    "NQ": {"10-27": "short ~29456 (Trump news)", "11-05": "short 28344.75 RR 2.21, BE", "11-10": "short 09:00, tp day low, win",
           "11-19": "short ~11:00 RR 3.27, BE", "11-21": "short 22:00, BE", "12-03": "short, +$400", "12-12": "short, loss"},
    "CL": {"10-13": "short ~92.8, +$400", "10-16": "short ~95.7, win", "11-03": "long 97.27 / 96.19 / 98.69, +$523",
           "11-04": "short, stop too tight, -$500", "11-21": "short 11:30, BE", "11-25": "short ~79.8 / 80.4, stopped",
           "11-26": "long on holiday, loss", "12-04": "short 00:15, +$40"},
}


def check():
    """Base-rule trades on CME futures (Yahoo, ~60 days) next to the trades he showed on video."""
    for sym, mkt in (("GC", "GC"), ("NQ", "NQ"), ("CL", "CL")):
        b = to_15m(load(DATA / f"{sym}_y5m.csv"))
        tr = simulate(b, mkt, Rules())
        s = summary(tr, days_of(b))
        print(f"== {sym} {utc(b[0,0]).date()} .. {utc(b[-1,0]).date()}  {s}")
        mine = {}
        for t in tr:
            mine.setdefault(utc(t["t"]).astimezone(TPE).strftime("%m-%d"), []).append(t)
        for d, what in sorted(HIS[sym].items()):
            print(f"  {d} he: {what}")
            for t in mine.get(d, []):
                tw = utc(t["t"]).astimezone(TPE)
                print(f"        sim: {tw:%H:%M} TW {'long ' if t['sd'] > 0 else 'short'} entry {t['entry']:.2f} "
                      f"stop {t['stop']:.2f} tp {t['tgt']:.2f} rr {t['rr']:.2f} {t['why']:<6} {t['r']:+.2f}R")
        continue
        for t in tr:
            tw = utc(t["t"]).astimezone(TPE)
            print(f"  {tw:%m-%d %a %H:%M} TW  {'long ' if t['sd'] > 0 else 'short'} entry {t['entry']:.2f} "
                  f"stop {t['stop']:.2f}  {t['why']:<6} {t['r']:+.2f}R  ${t['usd']:+.0f}")


if __name__ == "__main__":
    main()
