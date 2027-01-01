"""Random examples of the entry, cut at the entry so that no result is visible. Run: python smc-full/fake_charts.py"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import fake_shift as F

plt.rcParams["font.sans-serif"] = ["Microsoft JhengHei"]
plt.rcParams["axes.unicode_minus"] = False
rng, fig = np.random.default_rng(3), plt.figure(figsize=(17, 9.5))
pick = [("XAU", "1m fast"), ("XAU", "1m slow"), ("EURUSD", "5m fast"), ("NQ", "5m slow"), ("BTC", "1m slow"), ("NQ", "1m fast")]
for n, (m, way) in enumerate(pick):
    d = F.scalp.load(m, F.P[m][2])
    marks = []
    F.trades(d[-90000:].reset_index(drop=True), m, marks=marks)
    marks = [x for x in marks if x[4] == way]
    s, f, (one, e, w, x, k), _, _, ses, side, price, stop = marks[rng.integers(len(marks))]
    p = F.low_before(f, e, one)
    ax, a, b = fig.add_subplot(2, 3, n + 1), max(0, p - 30), k + 1
    g = -side                                                                                # back to real prices
    for i in range(a, b):
        up = f["c"][i] * g >= f["o"][i] * g
        col = "#2a9d8f" if up else "#d1495b"
        ax.plot([i, i], [f["l"][i] * g, f["h"][i] * g], color=col, lw=.8)
        ax.plot([i, i], [f["o"][i] * g, f["c"][i] * g], color=col, lw=4, solid_capstyle="butt")
    H, L = (f["h"], f["l"])
    for i, y, name, down in ((p, L[p], "波段點", -1), (one, L[one], "1 假轉換", -1), (e, H[e], "H1", 1), (x, H[x], "2 掃過 H1", 1), (k, L[k], "3 確認", -1)):
        ax.annotate(name, (i, y * g), (0, 26 * down * g), textcoords="offset points", ha="center", fontsize=10, arrowprops=dict(arrowstyle="-", lw=.7))
    ax.hlines(H[e] * g, e, k + 2, color="#555", ls=":", lw=1)
    ax.hlines(price * g, k, k + 6, color="#1d4ed8", lw=1.6)
    ax.hlines(stop * g, k, k + 6, color="#b91c1c", lw=1.6)
    ax.text(k + 6.5, price * g, "進場", color="#1d4ed8", va="center")
    ax.text(k + 6.5, stop * g, "停損", color="#b91c1c", va="center")
    ax.set_xlim(a - 2, k + 14)
    ax.margins(y=.18)
    ax.set_title(f"{m}　{way.replace('fast', '快').replace('slow', '慢')}　{'做空' if side < 0 else '做多'}　{pd.Timestamp(f['t'][k], unit='s'):%Y-%m-%d %H:%M} UTC", fontsize=11)
    ax.set_xticks([])
fig.tight_layout()
fig.savefig(F.r.HERE / "fake_examples.png", dpi=75)
