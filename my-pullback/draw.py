"""One recent winner and loser per market (stop at least 0.3%), to check the rules by eye. Writes trades.png, or trades_v2.png with: python draw.py v2"""
import sys
import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt, backtest as B
plt.rcParams["font.family"] = "Microsoft JhengHei"; plt.rcParams["axes.unicode_minus"] = False
INK, SOFT, BLUE, ORANGE, AQUA = "#191919", "#666666", "#257de0", "#f47230", "#00b894"
V2 = sys.argv[1:] == ["v2"]
fig, axes = plt.subplots(4, 2, figsize=(17, 21), facecolor="white")
for (m, name), row in zip(B.MARKETS.items(), axes):
    t = pd.read_csv(B.DATA / f"{'v2' if V2 else 'trades'}_{m}.csv", parse_dates=["session"]); t = t[(t.kind != "range") & ((t.entry - t.stop0).abs() / t.entry >= (0.001 if V2 else 0.003))]
    b = B.group(B.load(m), "15min")
    for ax, how in zip(row, ("target", "stop")):
        r = t[t.how == how].iloc[-1]; x = b[b.session == r.session]
        n, up = np.arange(len(x)), (x.close >= x.open).to_numpy()
        ax.vlines(n, x.low, x.high, color=SOFT, lw=0.8)
        lo, ht = x[["open", "close"]].min(axis=1), (x.close - x.open).abs().clip(lower=(x.high.max() - x.low.min()) * 0.002)
        ax.bar(n, ht, 0.66, lo, color=np.where(up, "white", SOFT), edgecolor=SOFT, lw=0.8)
        i, j = (x.index.searchsorted(pd.to_datetime(q, unit="ms"), side="right") - 1 for q in (r.t, r.t_out))
        for y, c, w in ((r.target, AQUA, "止盈"), (r.entry, BLUE, "進場"), (r.stop0, ORANGE, "止損")):
            ax.hlines(y, max(i - 6, 0), len(x) + 1, color=c, lw=2); ax.text(len(x) + 1.8, y, f"{w} {y:,.2f}", va="center", color=INK, fontsize=10)
        y = x.iloc[:i]; mid = (y.high.max() + y.low.min()) / 2           # the day's range before the entry bar
        ax.hlines(mid, 0, len(x) + 1, color="#bbbbbb", lw=1); ax.text(0, mid, "50%", va="bottom", color=SOFT, fontsize=9)
        ax.plot(i, r.entry, "o", ms=9, color=BLUE, mec="white", mew=2, zorder=5); ax.plot(j, r.exit, "s", ms=9, color=INK, mec="white", mew=2, zorder=5)
        tw = x.index.tz_localize("UTC").tz_convert("Asia/Taipei"); k = np.arange(0, len(x), 12)
        ax.set_xticks(k, [tw[q].strftime("%H:%M") for q in k]); ax.set_xlim(-1, len(x) + 17)
        day = "順勢日" if r.kind == "with" else "回調日"
        ax.set_title(f"{name}  {tw[i]:%Y-%m-%d %H:%M}  {'做多' if r.side > 0 else '做空'}（{day}）  賺賠比 {r.rr:.2f}  {'打到止盈' if how == 'target' else '止損'} {r.net:+.2f}R", loc="left", fontsize=12, color=INK)
        ax.tick_params(colors=SOFT, labelsize=9); ax.spines[["top", "right"]].set_visible(False); ax.spines[["left", "bottom"]].set_color("#cccccc")
fig.suptitle(("第二版（叮懶 SNR 的止損和管理，盈虧比至少 2）" if V2 else "照你的規則") + "，程式實際進出的單（15 分鐘，台灣時間；圓點 = 進場，方塊 = 出場；空心 = 漲，實心 = 跌）", x=0.02, ha="left", fontsize=15, color=INK)
fig.tight_layout(rect=(0, 0, 1, 0.975)); fig.savefig(B.HERE / ("trades_v2.png" if V2 else "trades.png"), dpi=80)
