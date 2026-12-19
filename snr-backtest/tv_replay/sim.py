"""Walk one order through bars.csv by the replay rules and print what happened.

Fill on touch; entry and stop in the same candle = stop; the target only from the
candle after the fill; no fills in the candle before and at the London / New York
open; at the London and New York checks a trade in profit moves its stop to entry,
any other trade closes at that close; everything closes at the 23:45 candle close.

usage: python sim.py long|short ENTRY STOP TARGET "YYYY-MM-DD HH:MM" [LAST "YYYY-MM-DD HH:MM"]
       the time is the first candle in which the order can fill.
"""
import sys
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
FMT = "%Y-%m-%d %H:%M"


def load():
    out = []
    for line in (HERE / "bars.csv").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        t, o, h, l, c = [x.strip() for x in line.split(",")]
        out.append((datetime.strptime(t, FMT), float(o), float(h), float(l), float(c)))
    return out


def ny(t):
    return "22:15" if t >= datetime(2026, 11, 2) else "21:15"


def nofill(t):
    hm = f"{t:%H:%M}"
    n = ny(t)
    n2 = (datetime.strptime(n, "%H:%M") + timedelta(minutes=15)).strftime("%H:%M")
    return hm in ("15:45", "16:00", n, n2)


def main():
    side, entry, stop, tgt, start = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), sys.argv[5]
    sd = 1 if side == "long" else -1
    start = datetime.strptime(start, FMT)
    bars = [b for b in load() if b[0] >= start]
    risk = abs(entry - stop)
    filled = None
    for t, o, h, l, c in bars:
        if filled is None:
            if t.date() != start.date() and t.hour >= 7:
                print(f"not filled by {t:%m/%d %H:%M}")
                return
            if nofill(t):
                continue
            if (sd > 0 and l <= entry) or (sd < 0 and h >= entry):
                filled = t
                print(f"fill {t:%m/%d %H:%M} at {entry}  (o {o} h {h} l {l} c {c})")
                if (sd > 0 and l <= stop) or (sd < 0 and h >= stop):
                    print(f"stop in the fill candle -> {(stop - entry) * sd / risk:+.3f}R")
                    return
            continue
        if (sd > 0 and l <= stop) or (sd < 0 and h >= stop):
            why = "break-even" if stop == entry else "stop"
            print(f"{why} {t:%m/%d %H:%M} at {stop} -> {(stop - entry) * sd / risk:+.3f}R")
            return
        if (sd > 0 and h >= tgt) or (sd < 0 and l <= tgt):
            print(f"target {t:%m/%d %H:%M} at {tgt} -> {(tgt - entry) * sd / risk:+.3f}R")
            return
        hm = f"{t:%H:%M}"
        if hm in ("15:45", ny(t)):
            if (c - entry) * sd > 0:
                print(f"check {t:%m/%d %H:%M} close {c}: in profit, stop to entry {entry}")
                stop = entry
            else:
                print(f"check {t:%m/%d %H:%M} close {c}: not in profit, close -> {(c - entry) * sd / risk:+.3f}R")
                return
        if hm == "23:45":
            print(f"00:00 close {t:%m/%d %H:%M} at {c} -> {(c - entry) * sd / risk:+.3f}R")
            return
    print(f"still {'pending' if filled is None else 'open'} at the last bar read")


if __name__ == "__main__":
    main()
