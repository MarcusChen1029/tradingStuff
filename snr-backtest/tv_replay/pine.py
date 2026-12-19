"""Write snr_orders.pine, a TradingView indicator that draws orders P to AM of LOG.md.

Orders A to O are drawn by hand on the TradingView chart; the free plan's
30-drawing cap stopped there. This script draws the rest the way the day
charts do (charts.py): a filled trade is a target zone and a stop zone from
its fill to its exit, with its order line dashed before the fill; an order
that never filled is a grey dashed line, cut at each check it spans. Each
order's label shows its reason and outcome from LOG.md when hovered.

Usage:  python pine.py        (then paste snr_orders.pine into the Pine Editor)
"""
import itertools
from datetime import timedelta
from pathlib import Path

import charts

HERE = Path(__file__).resolve().parent
FIRST = "P"  # the first order that is not drawn by hand
QUARTER = timedelta(minutes=15)

HEADER = """//@version=6
indicator("叮懶SNR 重播：P 之後的單", shorttitle="SNR 重播", overlay=true, max_boxes_count=100, max_lines_count=200, max_labels_count=100)
// Orders P to AM of snr-backtest/tv_replay/LOG.md, written by pine.py. Times are Taiwan time (GMT+8).
// Filled trade: target zone (green) and stop zone (red) from the fill to the exit; its order line is dashed before the fill.
// Unfilled order: grey dashed line. A check (London 15:45; New York 21:15, from 11/02 22:15) cancels waiting orders.
// The free plan keeps only the last few weeks of 15-minute bars: older orders show on the 1-hour chart.
// Hover a label to read the order's reason and outcome.
tw(m, d, h, mi) => timestamp("GMT+8", 2026, m, d, h, mi, 0)
zoneBox(t0, t1, a, b, c) => box.new(t0, math.max(a, b), t1, math.min(a, b), xloc=xloc.bar_time, bgcolor=color.new(c, 85), border_color=color.new(c, 50))
waitLine(t0, t1, y, c) => line.new(t0, y, t1, y, xloc=xloc.bar_time, color=c, style=line.style_dashed, width=1)
heldLine(t0, t1, y) => line.new(t0, y, t1, y, xloc=xloc.bar_time, color=chart.fg_color, width=1)
orderTag(x, y, s, c, tip) => label.new(x, y, s, xloc=xloc.bar_time, style=label.style_label_lower_left, color=color.new(chart.bg_color, 20), textcolor=c, size=size.small, tooltip=tip)
WIN = #0aac23
LOSS = #dc3c3d"""


def rank(letter):
    return (len(letter), letter)  # A..Z, then AA..AM


def tw(dt):
    return f"tw({dt.month}, {dt.day}, {dt.hour}, {dt.minute})"


def tip(o, side):
    """The label's hover text: the order's prices, then the reason and the outcome as LOG.md gives them."""
    entry, stop, tp = o["cells"]
    text = (f"{o['day']:%m/%d} {o['at']:%H:%M} 起掛{side}單：進場 {entry}，停損 {stop}，停利 {tp}"
            f"\n\n理由：{o['reason']}\n\n結果：{o['result']}").replace("**", "")
    assert '"' not in text and "\\" not in text, text
    return '"' + text.replace("\n", "\\n") + '"'


def main():
    trades, pending = charts.load_orders()
    name = (f"o{i}" for i in itertools.count(1))
    out = [HEADER]
    counts = {"box": 0, "line": 0, "label": 0}

    def var(kind, call):
        counts[kind] += 1
        out.append(f"var {next(name)} = {call}")

    for day in sorted({t["day"] for t in trades} | {p["day"] for p in pending}):
        day_trades = [t for t in trades if t["day"] == day]
        day_pending = [p for p in pending if p["day"] == day]
        order_times = sorted([t["at"] for t in day_trades] + [p["at"] for p in day_pending])
        day_end = day.replace(hour=23, minute=45) + QUARTER
        items = [("trade", t) for t in day_trades] + [("pending", p) for p in day_pending]
        for kind, o in sorted(items, key=lambda item: item[1]["at"]):
            if rank(o["letter"]) < rank(FIRST):
                continue
            side = "多" if o["side"] == "long" else "空"
            if kind == "trade":
                fill, exit_, _ = charts.simulate(o)
                right = exit_ + QUARTER  # the box covers the exit bar
                text = f"#{o['n']} {o['letter']} {side} {o['r']:+.2f}R".replace("-", "−")
                out.append(f"// {text}: {day:%m/%d} order {o['at']:%H:%M}, fill {fill:%H:%M}, exit {exit_:%H:%M}")
                var("box", f"zoneBox({tw(fill)}, {tw(right)}, {o['entry']:.2f}, {o['tp']:.2f}, WIN)")
                var("box", f"zoneBox({tw(fill)}, {tw(right)}, {o['entry']:.2f}, {o['stop']:.2f}, LOSS)")
                var("line", f"heldLine({tw(fill)}, {tw(right)}, {o['entry']:.2f})")
                for s, e, cut in charts.live_spans(o["at"], fill, day, put_back=True):
                    var("line", f"waitLine({tw(s)}, {tw(e + QUARTER if cut else e)}, {o['entry']:.2f}, chart.fg_color)")
                top = max(o["entry"], o["tp"], o["stop"])
                var("label", f'orderTag({tw(fill)}, {top:.2f}, "{text}", chart.fg_color, {tip(o, side)})')
            else:
                later = [x for x in order_times if x > o["at"]]
                until = later[0] if later else day_end
                text = f"{o['letter']} {side}（沒成交）"
                out.append(f"// {text}: {day:%m/%d} order {o['at']:%H:%M}")
                for s, e, cut in charts.live_spans(o["at"], until, day, put_back="重掛" in o["result"]):
                    var("line", f"waitLine({tw(s)}, {tw(e + QUARTER if cut else e)}, {o['entry']:.2f}, color.gray)")
                var("label", f'orderTag({tw(o["at"])}, {o["entry"]:.2f}, "{text}", color.gray, {tip(o, side)})')

    path = HERE / "snr_orders.pine"
    path.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")  # LF, as the Pine Editor holds it
    print(path.name, len(out), "lines", counts)


if __name__ == "__main__":
    main()
