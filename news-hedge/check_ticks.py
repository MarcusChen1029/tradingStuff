"""Are the quote files read correctly? Clock, field order and prices, checked against the news minute and OKX's gold swap."""
import json

import numpy as np

import fetch_ticks as ft
import ticks as tk

ok = [(p, t) for p in tk.POINT for t in ft.news() if all((ft.OUT / f).exists() for f in ft.paths(t) if f.startswith(p))]
kinds = {e["ts"]: "+".join(e["kinds"]) for e in json.loads((tk.DATA / "events.json").read_text(encoding="utf-8"))}
z = np.load(tk.DATA / "XAU.npz")
oks = dict(zip(z["ts"].tolist(), z["x"][:, 3]))
bad, peak, gap, same = 0, [], [], []
for p, t in ok:
    got = tk.load(p, t)
    if isinstance(got, str):
        print(p, ft.utc(t), kinds[t], got)
        continue
    q, atr = got
    for c in (q.cbid, q.cask):
        bad += int((c[:, 1] < c[:, [0, 3]].max(1)).sum() + (c[:, 2] > c[:, [0, 3]].min(1)).sum())
    bad += int((q.ask < q.bid).sum())
    m = (q.bid + q.ask) / 2
    sec = [m[min(q.at(t + s * 1000), len(m) - 1)] for s in range(-60, 121)]
    peak.append(int(np.abs(np.diff(sec)).argmax()) - 59)
    if p == "XAUUSD":                                   # one-minute moves here and on OKX, minutes -1 to +25
        ends = [t + k * 60_000 for k in range(-1, 26)]
        if all(e - 60_000 in oks for e in ends):
            a = np.diff([m[q.at(e - 1)] for e in ends])
            for lag in (-1, 0, 1):
                if all(e + (lag - 1) * 60_000 in oks for e in ends):
                    same.append((lag, np.corrcoef(a, np.diff([oks[e + (lag - 1) * 60_000] for e in ends]))[0, 1]))
            gap.append(m[q.at(ends[0] - 1)] / oks[ends[0] - 60_000] - 1)
    if len(peak) <= 12:
        w = q.ask - q.bid
        print(p, ft.utc(t), kinds[t], len(q.t), "quotes, price", round(m[0], 5), "ATR", round(atr, 5), "spread in", round(w[0], 5),
              "widest in the news minute", round(w[(q.t >= t) & (q.t < t + 60_000)].max(initial=0), 5), "largest 1 s move at second", peak[-1])
print(len(ok), "pair-times on disk; impossible candles or quotes:", bad)
print("second of the largest move, share within 0..5 s:", round(np.mean([0 <= s <= 5 for s in peak]), 2), "median", np.median(peak))
for lag in (-1, 0, 1):
    v = [c for l, c in same if l == lag]
    if v:
        print("gold vs OKX, minute shift", lag, "correlation of 1-minute moves", round(np.mean(v), 3), "in", len(v), "times")
if gap:
    print("gold price here vs OKX: mean gap", f"{100 * np.mean(gap):+.3f}%")
