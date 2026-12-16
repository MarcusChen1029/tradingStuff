"""What simple trades along the walk-forward predictions would have done. Research only, not advice.

report() makes D.strategy in web/stats.js. A figure is [n, mean, ±], the error taken with whole UTC
days as the independent units. Returns are basis points of the traded amount. Fees are OKX's regular
tier: taker 5 and maker 2 bps a side (BTC's spread, about 0.02 bps, is ignored). A limit order counts
as filled only when the price trades through it.
"""
import numpy as np

import stats as S

TAKER, MAKER = 5.0, 2.0
MARK = .05                      # a mark: the chance is at least 5 points from 50%
QUIET = (5, 6)                  # sessions none and weekend: no stock market open
BANDS = [(0, .03), (.03, .05), (.05, .08), (.08, .12), (.12, None)]
HOLD = (1, 2, 4, 8)
LIMIT = (0, .25)                # how far a limit order waits from the open, in usual ranges


def stat(v, t, digits=2):
    """[n, mean, ± from whole days]; None where there is too little."""
    v = np.asarray(v, float)
    if len(np.unique(t // S.DAY)) < 2:
        return [len(v), round(float(v.mean()), digits) if len(v) else None, None]
    mean, se = S.cluster_se(v, t)
    return [len(v), round(mean, digits), round(se, digits)]


def through(side, px, h, l):
    """A buy limit fills only if the price trades below it, a sell limit only if above it."""
    return np.where(side > 0, l < px * (1 - 1e-7), h > px * (1 + 1e-7))


def limit_in(side, o, h, l, c):
    """Limit at the open price, market out at the close: filled?, gross return (bps)."""
    return through(side, o, h, l), side * (c / o - 1) * 1e4


def execution(sign, k, usual, o, h, l, c):
    """Someone buys (sign 1) or sells (-1) during the candle anyway. A limit k usual ranges better than
    the open, done by market at the close if it is not filled: filled?, cost against a market order
    at the open (bps, fees included; negative = cheaper)."""
    px = o * (1 - sign * k * usual)
    fill = through(sign, px, h, l)
    return fill, np.where(fill, sign * (px / o - 1) * 1e4 + MAKER, sign * (c / o - 1) * 1e4 + TAKER) - TAKER


def trades(f, t, p, by, ret, days):
    """S1, S2, S4, S6 and S7 for one timeframe's walk-forward rows."""
    j = np.searchsorted(f["t"], t)
    assert (f["t"][j] == t).all()
    o, h, l, c = (f[k][j].astype(float) for k in "ohlc")
    d, conf, quiet = np.sign(p - .5), np.abs(p - .5), np.isin(by, QUIET)
    mark, g = conf >= MARK, d * ret
    out = dict(S1={}, S2={}, S4={}, S6={})
    for hours, sel in (("all", mark), ("quiet", mark & quiet)):
        out["S1"][hours] = dict(n=int(sel.sum()), per_day=round(sel.sum() / days, 2), win=stat(g[sel] > 2 * TAKER, t[sel], 4),
                                gross=stat(g[sel], t[sel]), net=stat(g[sel] - 2 * TAKER, t[sel]))
    coin = np.random.default_rng(3).choice([-1.0, 1.0], len(d))
    for name, side in (("signal", d), ("random", coin)):
        fill, gross = limit_in(side[mark], o[mark], h[mark], l[mark], c[mark])
        tm = t[mark]
        out["S2"][name] = dict(fill=stat(fill, tm, 4), gross=stat(gross[fill], tm[fill]), net=stat(gross[fill] - MAKER - TAKER, tm[fill]))
    for who, sign in (("buy", 1.0), ("sell", -1.0)):
        lean = sign * (p - .5)              # > 0: the model expects the price to move this trader's way
        groups = (("against", lean <= -MARK), ("near", np.abs(lean) < MARK), ("with", lean >= MARK))
        out["S4"][who] = {}
        for k in LIMIT:
            fill, cost = execution(sign, k, f["usual"][j], o, h, l, c)
            out["S4"][who][str(k)] = {name: dict(fill=stat(fill[sel], t[sel], 4), cost=stat(cost[sel], t[sel])) for name, sel in groups}
    for k in HOLD:
        sel = mark & (j + k - 1 < len(f["c"]))
        g2 = d[sel] * (f["c"][j[sel] + k - 1] / o[sel] - 1) * 1e4
        out["S6"][str(k)] = dict(gross=stat(g2, t[sel]), net=stat(g2 - 2 * TAKER, t[sel]))
    out["S7"] = {hours: [dict(lo=round(lo * 100), hi=hi and round(hi * 100), right=stat((np.sign(ret) == d)[sel], t[sel], 4),
                              said=round(float(np.maximum(p, 1 - p)[sel].mean()), 4) if sel.any() else None)
                         for lo, hi in BANDS for sel in [(conf >= lo) & (conf < (hi or 1)) & keep]]
                 for hours, keep in (("all", np.ones(len(t), bool)), ("quiet", quiet))}
    return out


def report(frames, rows, end):
    """D.strategy from BTC's candles and walk-forward rows {tf: (time, chance, session, return)},
    over all walk-forward rows and over the newest 90 days."""
    first = int(rows["15m"][0][~np.isnan(rows["15m"][1])].min())
    starts = dict(all=first, d90=max(first, end - 90 * S.DAY))
    out = dict(fees=dict(taker=TAKER, maker=MAKER), spans={k: dict(start=v, end=end, days=round((end - v) / S.DAY, 1)) for k, v in starts.items()})
    for span, start in starts.items():
        days = (end - start) / S.DAY
        out[span] = dict(cost={})
        for tf in S.TFS:
            f = frames[tf]
            m = f["t"] >= start
            move = stat(np.abs(f["ret"][m]), f["t"][m])
            out[span]["cost"][tf] = dict(move=move, even=[round(50 + 100 * fee / (2 * move[1]), 1) for fee in (2 * TAKER, MAKER + TAKER, 2 * MAKER)])
        for tf, (t, p, by, ret) in rows.items():
            k = ~np.isnan(p) & (t >= start)
            t, p, by, ret = (v[k] for v in (t, p, by, ret))
            sel = np.abs(p - .5) >= MARK
            out[span]["cost"][tf]["marks"] = stat((np.sign(ret) == np.sign(p - .5))[sel], t[sel], 4)
            out[span][tf] = trades(frames[tf], t, p, by, ret, days)
    return out


def lines(d):
    """A few readable lines for the console."""
    for span in ("all", "d90"):
        s = d[span]
        yield f"strategy {span} ({d['spans'][span]['days']} days): cost " + "; ".join(
            f"{tf} |move| {c['move'][1]} bps, break-even {'/'.join(map(str, c['even']))}%" + (f", marks right {c['marks'][1]}" if "marks" in c else "")
            for tf, c in s["cost"].items())
        for tf in ("15m", "1h"):
            x = s[tf]
            yield (f"  {tf} S1 marks n {x['S1']['all']['n']} ({x['S1']['all']['per_day']}/day) gross {x['S1']['all']['gross'][1:]} net {x['S1']['all']['net'][1:]}"
                   f" | quiet gross {x['S1']['quiet']['gross'][1:]} net {x['S1']['quiet']['net'][1:]}"
                   f" | S2 fill {x['S2']['signal']['fill'][1]} net {x['S2']['signal']['net'][1:]} (coin {x['S2']['random']['net'][1:]})")
            yield (f"  {tf} S4 buy limit at open: " + ", ".join(f"{g} {v['cost'][1:]} fill {v['fill'][1]}" for g, v in x["S4"]["buy"]["0"].items())
                   + " | 0.25 away: " + ", ".join(f"{g} {v['cost'][1:]} fill {v['fill'][1]}" for g, v in x["S4"]["buy"]["0.25"].items()))
            yield (f"  {tf} S6 " + ", ".join(f"hold {k} gross {v['gross'][1]} net {v['net'][1]}" for k, v in x["S6"].items())
                   + " | S7 " + ", ".join(f"{b['lo']}-{b['hi'] or ''}: {b['right'][1]} (n {b['right'][0]}, said {b['said']})" for b in x["S7"]["all"]))
