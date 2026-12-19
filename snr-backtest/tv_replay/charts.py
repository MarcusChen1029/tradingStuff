"""Draw one chart per trading day: 15m candles plus every order in LOG.md.

A filled trade is a position box (target zone and stop zone) from its fill to
the exit that sim.py reports, with a dashed entry line from the order time to
the fill. An order that never filled is a grey dashed line at its entry price
until it was replaced or cancelled at a check. sim.py's R is compared with the
R written in LOG.md, and the totals are printed.

Usage:  python charts.py        (writes charts/YYYY-MM-DD.png)
"""
import bisect
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402

HERE = Path(__file__).resolve().parent
YEAR = 2026
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
GOOD, BAD = "#0aac23", "#dc3c3d"
NUM = re.compile(r"-?\d+(?:\.\d+)?")
STAMP = re.compile(r"(\d\d/\d\d \d\d:\d\d)")


def pick_font():
    names = {f.name for f in font_manager.fontManager.ttflist}
    for name in ("Microsoft JhengHei", "Microsoft YaHei", "Noto Sans CJK TC", "PingFang TC"):
        if name in names:
            return [name, "DejaVu Sans"]
    return ["DejaVu Sans"]


def load_bars():
    bars = []
    for line in (HERE / "bars.csv").read_text(encoding="utf-8").splitlines():
        if not line[:1].isdigit():
            continue
        t, o, h, l, c = line.split(",")
        bars.append((datetime.strptime(t, "%Y-%m-%d %H:%M"), float(o), float(h), float(l), float(c)))
    bars.sort()
    return bars


def table_rows(text, start, end):
    part = text.split(start, 1)[1].split(end, 1)[0]
    rows = []
    for line in part.splitlines():
        if line.startswith("| ") and not line.startswith("|---"):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows


def day_of(cell):
    m, d = re.match(r"(\d+)/(\d+)", cell).groups()
    return datetime(YEAR, int(m), int(d))


def at_time(day, cell):
    h, m = re.search(r"(\d\d):(\d\d)", cell).groups()
    return day.replace(hour=int(h), minute=int(m))


def stamp(text):
    return datetime.strptime(f"{YEAR}/{text}", "%Y/%m/%d %H:%M")


def load_orders():
    text = (HERE / "LOG.md").read_text(encoding="utf-8")
    trades, pending = [], []
    for c in table_rows(text, "## 交易紀錄", "## 沒成交的掛單"):
        if not c[0].isdigit():
            continue
        day = day_of(c[1])
        r = re.search(r"\*\*([−+-]?\d+\.\d+)R\*\*", c[9])
        letter = re.search(r"代號 ([A-Z]+)", c[8])
        trades.append(dict(n=int(c[0]), day=day, side="long" if c[2] == "多" else "short",
                           at=at_time(day, c[3]), entry=float(NUM.search(c[4]).group()),
                           stop=float(NUM.search(c[5]).group()), tp=float(NUM.search(c[6]).group()),
                           letter=letter.group(1) if letter else "?",
                           r=float(r.group(1).replace("−", "-")) if r else None))
    for c in table_rows(text, "## 沒成交的掛單", "## 每日小計"):
        if not re.match(r"\d+/\d+", c[0]):
            continue
        day = day_of(c[0])
        letter = re.match(r"[A-Z]+", c[6])
        pending.append(dict(day=day, side="long" if c[1] == "多" else "short", at=at_time(day, c[2]),
                            entry=float(NUM.search(c[3]).group()),
                            letter=letter.group() if letter else "?", result=c[8]))
    return trades, pending


def simulate(t):
    args = [sys.executable, "sim.py", t["side"], str(t["entry"]), str(t["stop"]), str(t["tp"]),
            f"{t['at']:%Y-%m-%d %H:%M}"]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    out = subprocess.run(args, cwd=HERE, capture_output=True, text=True, encoding="utf-8", env=env).stdout
    fill = exit_ = r = None
    for line in out.splitlines():
        if line.startswith("fill") and STAMP.search(line):
            fill = stamp(STAMP.search(line).group(1))
        if "->" in line:
            # "stop in the fill candle -> -1.000R" carries no time: the exit is the fill candle
            exit_ = stamp(STAMP.search(line).group(1)) if STAMP.search(line) else fill
            r = float(re.search(r"->\s*([-+]?\d+\.\d+)R", line).group(1))
    return fill, exit_, r


def checks(day):
    ny = (22, 15) if day >= datetime(YEAR, 11, 2) else (21, 15)
    return [("倫敦檢查", day.replace(hour=15, minute=45)), ("紐約檢查", day.replace(hour=ny[0], minute=ny[1]))]


def draw_day(day, bars, trades, pending):
    start = day.replace(hour=6 if day < datetime(YEAR, 11, 2) else 7)
    end = day.replace(hour=23, minute=45)
    rows = [b for b in bars if start <= b[0] <= end]
    if len(rows) < 20:  # bars.csv starts 10/26 23:30; earlier days have TradingView boxes A-M only
        return None
    times = [b[0] for b in rows]

    def xi(t):
        return min(max(bisect.bisect_left(times, t), 0), len(times) - 1)

    fig, ax = plt.subplots(figsize=(14, 6.2), dpi=110)
    fig.patch.set_facecolor("#ffffff")
    for i, (_, o, h, l, c) in enumerate(rows):
        ax.vlines(i, l, h, color=INK2, lw=0.8, zorder=2)
        ax.add_patch(Rectangle((i - 0.32, min(o, c)), 0.64, max(abs(c - o), 0.05),
                               facecolor="#ffffff" if c >= o else INK2, edgecolor=INK2, lw=0.8, zorder=3))

    day_r = 0.0
    for t in trades:
        fill, exit_, r = t["sim"]
        if fill is None:
            continue
        x0, x1 = xi(fill) - 0.5, xi(exit_) + 0.5
        ax.add_patch(Rectangle((x0, min(t["entry"], t["tp"])), x1 - x0, abs(t["tp"] - t["entry"]),
                               facecolor=GOOD, alpha=0.14, edgecolor=GOOD, lw=1, zorder=1))
        ax.add_patch(Rectangle((x0, min(t["entry"], t["stop"])), x1 - x0, abs(t["stop"] - t["entry"]),
                               facecolor=BAD, alpha=0.14, edgecolor=BAD, lw=1, zorder=1))
        ax.hlines(t["entry"], xi(t["at"]) - 0.5, x0, color=INK, lw=1.2, ls=(0, (4, 3)), zorder=4)
        ax.hlines(t["entry"], x0, x1, color=INK, lw=1.2, zorder=4)
        top = max(t["entry"], t["tp"], t["stop"])
        side = "多" if t["side"] == "long" else "空"
        rr = t["r"] if t["r"] is not None else r
        ax.text(x0, top, f" #{t['n']} {t['letter']} {side} {rr:+.2f}R".replace("-", "−"),
                va="bottom", ha="left", fontsize=9.5, color=INK, zorder=6)
        day_r += rr

    order_times = sorted([t["at"] for t in trades] + [p["at"] for p in pending])
    for p in pending:
        later = [t for t in order_times if t > p["at"]]
        stop_at = later[0] if later else end + timedelta(minutes=15)
        if "撤單" in p["result"] and "同一個價位重掛" not in p["result"]:
            for _, ct in checks(day):
                if p["at"] <= ct < stop_at:
                    stop_at = ct
                    break
        x0, x1 = xi(p["at"]) - 0.5, (xi(stop_at) - 0.5) if stop_at <= end else len(rows) - 0.5
        side = "多" if p["side"] == "long" else "空"
        ax.hlines(p["entry"], x0, x1, color=INK2, lw=1.2, ls=(0, (4, 3)), zorder=4)
        ax.text(x0, p["entry"], f" {p['letter']} {side}（沒成交）", va="bottom", ha="left",
                fontsize=9, color=INK2, zorder=6)

    for label, ct in checks(day):
        if start <= ct <= end:
            x = xi(ct) + 0.5
            ax.axvline(x, color=AXIS, lw=1, zorder=0)
            ax.text(x, 1.0, f" {label}", transform=ax.get_xaxis_transform(), va="top", ha="left",
                    fontsize=8.5, color=INK2)

    ticks = [i for i, t in enumerate(times) if t.minute == 0 and t.hour % 2 == 0]
    ax.set_xticks(ticks, [f"{times[i]:%H:%M}" for i in ticks])
    ax.set_xlim(-1, len(rows))
    ax.autoscale_view(scalex=False)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(AXIS)
    ax.tick_params(colors=INK2, labelsize=9)
    if times[-1] < end:
        ax.text(1.0, 0.02, f"{times[-1] + timedelta(minutes=15):%H:%M} 之後這天只讀了 1 小時 K，沒有畫",
                transform=ax.transAxes, ha="right", va="bottom", fontsize=9, color=INK2)

    filled = [t for t in trades if t["sim"][0] is not None]
    week = "一二三四五六日"[day.weekday()]
    fig.suptitle(f"{day.month}/{day.day}（{week}）OANDA:XAUUSD 15 分", x=0.06, y=0.985, ha="left",
                 fontsize=14, color=INK)
    sub = f"成交 {len(filled)} 筆，合計 {day_r:+.2f}R".replace("-", "−")
    ax.set_title(sub + "　時間是台灣時間；方塊從成交畫到出場", loc="left", fontsize=10, color=INK2, pad=18)
    handles = [Patch(facecolor=GOOD, alpha=0.3, edgecolor=GOOD, label="停利區"),
               Patch(facecolor=BAD, alpha=0.3, edgecolor=BAD, label="停損區"),
               Line2D([], [], color=INK, lw=1.2, ls=(0, (4, 3)), label="掛單到成交"),
               Line2D([], [], color=INK2, lw=1.2, ls=(0, (4, 3)), label="沒成交的掛單")]
    ax.legend(handles=handles, loc="upper right", bbox_to_anchor=(1.0, 1.1), ncol=4, frameon=False,
              fontsize=9, labelcolor=INK2)
    fig.tight_layout()
    out = HERE / "charts" / f"{day:%Y-%m-%d}.png"
    out.parent.mkdir(exist_ok=True)
    fig.savefig(out, facecolor="#ffffff")
    plt.close(fig)
    return out


def main():
    plt.rcParams["font.family"] = pick_font()
    plt.rcParams["axes.unicode_minus"] = False
    bars = load_bars()
    trades, pending = load_orders()
    first = bars[0][0]
    for t in trades:
        t["sim"] = simulate(t) if t["at"] > first else (None, None, None)
        if t["at"] <= first:
            continue
        if t["sim"][2] is None or t["r"] is None or abs(t["sim"][2] - t["r"]) > 0.006:
            print(f"CHECK #{t['n']}: LOG {t['r']}  sim {t['sim'][2]}")
    for day in sorted({t["day"] for t in trades} | {p["day"] for p in pending}):
        out = draw_day(day, bars, [t for t in trades if t["day"] == day],
                       [p for p in pending if p["day"] == day])
        print(f"{day:%m/%d}", out.name if out else "no 15m bars")
    rs = [t["r"] for t in trades if t["r"] is not None]
    for name, sel in (("all", rs), ("long", [t["r"] for t in trades if t["side"] == "long"]),
                      ("short", [t["r"] for t in trades if t["side"] == "short"])):
        wins, losses = sum(r > 0 for r in sel), sum(r < 0 for r in sel)
        print(f"{name}: {len(sel)} trades  win {wins}  loss {losses}  be {len(sel) - wins - losses}  "
              f"win% {100 * wins / len(sel):.1f}  sum {sum(sel):+.2f}R  avg {sum(sel) / len(sel):+.3f}R")


if __name__ == "__main__":
    main()
