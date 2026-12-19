"""State of the SNR rules at the last revealed 15m bar (helper for the manual TradingView replay).

Reads bars.csv (Taiwan time, only bars already revealed on the chart) and prints the day's range,
ATR(14), the fib zone, the SNR levels near it, the 1h stop level and the order the rules give.
The logic mirrors backtest.py (levels, flips, touches, ATR, decision), with the manual stop rule
of LOG.md rule 5 (nearest unbroken 1h level beyond 0.25 ATR, buffer 1.5).

Usage: python state.py [--at "YYYY-MM-DD HH:MM"] [--tail N]
"""
import sys
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
from pathlib import Path

HERE = Path(__file__).resolve().parent
FMT = "%Y-%m-%d %H:%M"
M15 = timedelta(minutes=15)

# 15m levels born before the first bar of bars.csv: (price, side +1 support / -1 resistance, name)
SEEDS15 = [
    (3993.175, 1, "V 10/26 21:45"),
    (4023.24, -1, "A 10/26 22:45"),
]
# 15m levels whose first candle is missing from bars.csv but whose birth bar is in it
SEEDS15_AT = [
    (4016.555, 1, "2026-10-26 23:30", "V 10/26 23:15"),
]
# 1h levels from before the data: (price, side, usable from = close of the pair's 2nd 1h candle)
SEEDS1H = [
    (3985.485, 1, "2026-10-26 10:00"),
    (3993.175, 1, "2026-10-26 23:00"),
    (4023.24, -1, "2026-10-27 00:00"),
    (4015.73, 1, "2026-10-27 01:00"),
    (4026.23, -1, "2026-10-23 22:00"),
    (4030.67, -1, "2026-10-23 10:00"),
    (4046.265, -1, "2026-10-23 03:00"),
]


def r2(x, mode):
    return float(Decimal(f"{x:.6f}").quantize(Decimal("0.01"), rounding=mode))


GAPSET = set()   # first 15m bar after a stretch read only on the 1h chart ("# GAP" line in bars.csv)


def load():
    bars = []
    gap_next = False
    for line in (HERE / "bars.csv").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            if line[1:].strip().upper().startswith("GAP"):
                gap_next = True
            continue
        t, o, h, l, c = [x.strip() for x in line.split(",")]
        bars.append((datetime.strptime(t, FMT), float(o), float(h), float(l), float(c)))
        if gap_next:
            GAPSET.add(bars[-1][0])
            gap_next = False
    return bars


def load_h1():
    """1h bars read on the 1h chart for days not stepped at 15m (h1.csv, Taiwan time, bar open)."""
    f = HERE / "h1.csv"
    out = []
    if not f.exists():
        return out
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        t, o, h, l, c = [x.strip() for x in line.split(",")]
        t = datetime.strptime(t, FMT)
        out.append(dict(t=t, ct=t + timedelta(hours=1), o=float(o), h=float(h), l=float(l), c=float(c)))
    return out


def check(bars):
    for i, (t, o, h, l, c) in enumerate(bars):
        if h < max(o, c) or l > min(o, c):
            print(f"!! bad bar {t:%m/%d %H:%M}: o {o} h {h} l {l} c {c}")
        if i:
            pt, pc = bars[i - 1][0], bars[i - 1][4]
            gap = t - pt
            ok = gap == M15 or (gap == timedelta(hours=1, minutes=15) and t.hour in (6, 7)) or gap > timedelta(days=2) \
                or t in GAPSET
            if not ok:
                print(f"!! gap {pt:%m/%d %H:%M} -> {t:%m/%d %H:%M}")
            if abs(o - pc) > 1.5 and t not in GAPSET:
                print(f"!! open {o} far from previous close {pc} at {t:%m/%d %H:%M}")


def cme_day(t):
    return (t - timedelta(hours=7 if t >= datetime(2026, 11, 2) else 6)).date()


def atr_list(bars, n=14):
    tr = []
    for i, (t, o, h, l, c) in enumerate(bars):
        tr.append(h - l if i == 0 or t in GAPSET else max(h, bars[i - 1][4]) - min(l, bars[i - 1][4]))
    out = []
    for i in range(len(tr)):
        out.append(sum(tr[:n]) / n if i < n - 1 else sum(tr[i - n + 1:i + 1]) / n)
    return tr, out


def levels15(bars):
    n = len(bars)
    o = [b[1] for b in bars]
    h = [b[2] for b in bars]
    l = [b[3] for b in bars]
    c = [b[4] for b in bars]
    idx = {b[0]: i for i, b in enumerate(bars)}
    base = []
    for i in range(n - 1):
        if bars[i + 1][0] in GAPSET:      # the two candles are not neighbours on the chart
            continue
        if c[i] < o[i] and c[i + 1] > o[i + 1]:
            base.append((c[i], 1, i + 1, f"V {bars[i][0]:%m/%d %H:%M}"))
        elif c[i] > o[i] and c[i + 1] < o[i + 1]:
            base.append((c[i], -1, i + 1, f"A {bars[i][0]:%m/%d %H:%M}"))
    for p, s, name in SEEDS15:
        base.append((p, s, -1, name))
    for p, s, t, name in SEEDS15_AT:
        t = datetime.strptime(t, FMT)
        if t in idx:
            base.append((p, s, idx[t], name))
    allv = list(base)
    gaps = [i for i in range(1, n) if bars[i][0] - bars[i - 1][0] > timedelta(days=2) or bars[i][0] in GAPSET]
    for p, s, b, name in base:
        for j in range(b + 1, min(b + 400, n)):
            if (s == -1 and c[j] > p and c[j] > o[j]) or (s == 1 and c[j] < p and c[j] < o[j]):
                pre = " PRE-GAP" if any(b < g <= j for g in gaps) else ""
                allv.append((p, -s, j, f"{name} flipped {bars[j][0]:%m/%d %H:%M}{pre}"))
                break
    out = []
    for p, s, b, name in allv:
        tt = n
        for j in range(b + 1, n):
            if (s == 1 and l[j] <= p) or (s == -1 and h[j] >= p):
                tt = j
                break
        out.append(dict(p=p, s=s, born=b, touched=tt, name=name))
    return out


def hourly(bars):
    groups, keys = {}, []
    for b in bars:
        k = b[0].replace(minute=0)
        if k not in groups:
            groups[k] = []
            keys.append(k)
        groups[k].append(b)
    hb = []
    for k in keys:
        g = groups[k]
        if [x[0].minute for x in g] != [0, 15, 30, 45]:
            continue
        hb.append(dict(t=k, ct=k + timedelta(hours=1), o=g[0][1], h=max(x[2] for x in g),
                       l=min(x[3] for x in g), c=g[-1][4]))
    return hb


def levels1h(hb):
    lv = []
    for a, b in zip(hb, hb[1:]):
        if a["c"] < a["o"] and b["c"] > b["o"]:
            lv.append(dict(p=a["c"], s=1, use=b["ct"], name=f"1h V {a['t']:%m/%d %H:%M}"))
        elif a["c"] > a["o"] and b["c"] < b["o"]:
            lv.append(dict(p=a["c"], s=-1, use=b["ct"], name=f"1h A {a['t']:%m/%d %H:%M}"))
    for p, s, use in SEEDS1H:
        lv.append(dict(p=p, s=s, use=datetime.strptime(use, FMT), name=f"1h {'V' if s > 0 else 'A'} seed"))
    for L in lv:
        L["broken"] = None
        for x in hb:
            if x["ct"] <= L["use"]:
                continue
            if (L["s"] == 1 and x["c"] < L["p"] and x["c"] < x["o"]) or \
                    (L["s"] == -1 and x["c"] > L["p"] and x["c"] > x["o"]):
                L["broken"] = x["t"]
                break
    return lv


def tm(bars, i):
    return f"{bars[i][0]:%m/%d %H:%M}" if 0 <= i < len(bars) else "before data"


def state(allbars, k):
    bars = allbars[:k + 1]
    tk = bars[k][0]
    tr, at = atr_list(bars)
    a = at[k]
    day = cme_day(tk)
    s0 = next(i for i in range(len(bars)) if cme_day(bars[i][0]) == day)
    lo_i = hi_i = s0
    for i in range(s0, k + 1):
        if bars[i][3] <= bars[lo_i][3]:
            lo_i = i
        if bars[i][2] >= bars[hi_i][2]:
            hi_i = i
    lo, hi = bars[lo_i][3], bars[hi_i][2]
    move = hi - lo
    close = bars[k][4]
    o, h, l, c = bars[k][1:]
    print(f"bar {tk:%Y-%m-%d %H:%M} (closes {tk + M15:%H:%M})  O {o} H {h} L {l} C {c}  TR {tr[k]:.3f}")
    print(f"CME day {day}  day high {hi} ({tm(bars, hi_i)})  day low {lo} ({tm(bars, lo_i)})")
    print(f"ATR14 {a:.4f}  3ATR {3 * a:.3f}  move {move:.3f}  -> {'enough' if move >= 3 * a else 'too small'}")
    if not 8 <= tk.hour <= 23:
        print("hour outside 8-23: no decision at this close")
    if move < 3 * a or hi_i == lo_i:
        print("NO ORDER (move < 3 ATR)")
        return
    sd = 1 if hi_i > lo_i else -1
    leg0 = min(lo_i, hi_i)
    zlo, zhi = (lo, lo + 0.5 * move) if sd > 0 else (hi - 0.5 * move, hi)
    print(f"direction {'LONG' if sd > 0 else 'SHORT'}  leg0 {tm(bars, leg0)}  zone [{zlo:.4f}, {zhi:.4f}]  close {close}")
    lv = levels15(bars)
    near = sorted((x for x in lv if x["s"] == sd and zlo - 4 <= x["p"] <= zhi + 4 and x["born"] <= k),
                  key=lambda x: -x["p"])
    cands = []
    for x in near:
        why = []
        if x["touched"] <= k:
            why.append(f"touched {tm(bars, x['touched'])}")
        if x["born"] <= leg0:
            why.append("born before leg0")
        if not zlo <= x["p"] <= zhi:
            why.append("outside zone")
        if (x["p"] >= close) if sd > 0 else (x["p"] <= close):
            why.append("wrong side of close")
        if not why:
            cands.append(x)
            if "PRE-GAP" in x["name"]:
                print(f"WARN candidate {x['p']} is a flip of a level born before a data gap: check it on the 1h bars")
        print(f"   {x['p']:>10}  {x['name']:<36} born {tm(bars, x['born'])}  {'OK' if not why else '; '.join(why)}")
    if not cands:
        print("NO ORDER (no candidate level)")
        return
    px = max(x["p"] for x in cands) if sd > 0 else min(x["p"] for x in cands)
    tnow = tk + M15
    hb = hourly(bars)
    have = {x["t"] for x in hb}
    hb += [x for x in load_h1() if x["t"] not in have and x["ct"] <= tnow]
    hb.sort(key=lambda x: x["t"])
    l1 = levels1h(hb)
    live = [x for x in l1 if x["s"] == sd and x["use"] <= tnow and tnow - x["use"] <= timedelta(days=5)]
    print("1h levels on this side (live 5 days):")
    for x in sorted(live, key=lambda x: -x["p"]):
        print(f"   {x['p']:>10}  {x['name']:<22} usable {x['use']:%m/%d %H:%M}  "
              f"{'BROKEN ' + format(x['broken'], '%m/%d %H:%M') if x['broken'] else 'unbroken'}")
    ok1 = [x for x in live if x["broken"] is None and
           (x["p"] < px - 0.25 * a if sd > 0 else x["p"] > px + 0.25 * a)]
    if ok1:
        best = max(ok1, key=lambda x: x["p"]) if sd > 0 else min(ok1, key=lambda x: x["p"])
        stop, sname = (best["p"] - 1.5 if sd > 0 else best["p"] + 1.5), f"{best['name']} {best['p']}"
    else:
        stop, sname = (lo - 1.5 if sd > 0 else hi + 1.5), "day extreme"
    e = r2(px, ROUND_CEILING if sd > 0 else ROUND_FLOOR)
    tp = r2(hi if sd > 0 else lo, ROUND_FLOOR if sd > 0 else ROUND_CEILING)
    sl = r2(stop, ROUND_HALF_UP)
    risk = abs(e - sl)
    rr = abs(tp - e) / risk if risk > 0 else 0
    rr_raw = abs((hi if sd > 0 else lo) - px) / abs(px - stop)
    good = rr >= 1 and risk * 10 <= 500
    print(f"ORDER {'LONG' if sd > 0 else 'SHORT'} entry {e} (level {px})  stop {sl} (from {sname})  "
          f"target {tp}  risk {risk:.2f} (${risk * 10:.1f})  RR {rr:.3f} (unrounded {rr_raw:.3f})  "
          f"-> {'PLACE' if good else 'NO ORDER (RR < 1 or risk > $500)'}")


def main():
    bars = load()
    check(bars)
    k = len(bars) - 1
    if "--at" in sys.argv:
        t = datetime.strptime(sys.argv[sys.argv.index("--at") + 1], FMT)
        k = next(i for i, b in enumerate(bars) if b[0] == t)
    if "--tail" in sys.argv:
        m = int(sys.argv[sys.argv.index("--tail") + 1])
        tr, at = atr_list(bars[:k + 1])
        for i in range(max(0, k - m + 1), k + 1):
            t, o, h, l, c = bars[i]
            print(f"{t:%m/%d %H:%M}  {o:>9} {h:>9} {l:>9} {c:>9}  {'bull' if c > o else 'bear' if c < o else 'doji'}"
                  f"  TR {tr[i]:.3f}  ATR {at[i]:.3f}")
    state(bars, k)


if __name__ == "__main__":
    main()
