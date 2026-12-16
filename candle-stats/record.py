"""Write every next-candle prediction down before its candle closes, and score it afterwards.

data/predictions.db has one row per market, timeframe and candle. A row is added only while the
candle is still open and never changes after that, except to fill in how the candle closed.
Candles that came and went while the updater was off stay missing: nothing is added later.

`python record.py export DIR` / `import DIR` copy the log to and from day files DIR/YYYY/MM/DD.csv,
the form the cloud copy keeps it in on a git branch.
"""
import ast
import json
import os
import re
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

import numpy as np

import stats as S

HERE = Path(__file__).parent
DB = HERE / "data" / "predictions.db"
DAYS = 120           # history behind a prediction: enough for 20 daily candles in every market
BY_SESSION = ("15m", "1h")
EARLY = 20 * S.MIN   # a row is written at most this long before its candle opens
ON_TIME = 120_000    # a row written later than this after the open counts apart
TABLE = """CREATE TABLE IF NOT EXISTS prediction (
  market TEXT, tf TEXT, open INTEGER, close INTEGER,   -- the candle that is predicted
  made INTEGER,                                        -- when the row was written
  region INTEGER,                                      -- index into stats.REGIONS, -1 for 4h and 1d
  signal INTEGER,                                      -- 1: checked signal, the page shows `model`; 0: it shows `usual`
  model REAL, usual REAL,                              -- chance of green
  o REAL, c REAL,                                      -- filled in after the close
  PRIMARY KEY (market, tf, open)) WITHOUT ROWID"""
SHOWN = "SELECT *, CASE WHEN signal THEN model ELSE usual END p, (c > o) - (c < o) col FROM prediction"


def holidays():
    """{trading hours: closed days}, from the lists the page uses."""
    src = (HERE / "web" / "core.js").read_text(encoding="utf-8")
    out = {"utc": []}
    for kind in ("us", "cme"):
        days = ast.literal_eval(re.search(rf"{kind.upper()}_CLOSED = (\[.*?\])", src, re.S).group(1))
        out[kind] = np.array(days, "datetime64[D]").astype(np.int64)
    return out


def frames(bars, kind, closed, stop):
    """Finished candles of every timeframe from 15-minute bars, the way the page builds them."""
    keep = bars[0] >= stop - DAYS * S.DAY
    bars = [x[keep] for x in bars]
    return S.build(*bars, kind, S.TFS, np.setdiff1d(S.sessions(bars[0], kind)[0], closed), stop)


def following(after, tf, kind, closed):
    """(open, close, region) of the first candle at or after `after`, which is a candle's end."""
    t = after + np.arange(10 * 96) * S.M15
    day, off, ok = S.sessions(t, kind)
    i = np.flatnonzero(ok & ~np.isin(day, closed))[0]
    step, length = S.TF[tf], S.LENGTH[kind]
    n = length if tf == "1d" else min((off[i] // step + 1) * step, length)
    region = S.candle_region(t[i:i + 1], tf, kind)[0] if tf in BY_SESSION else -1
    return int(t[i]), int(t[i] - off[i] + n), int(region)


def predict(md, cols, pat, num, i=-1):
    """Chance of green after candle i (num: its numeric inputs); same sum as predict() in core.js."""
    z = md["b0"] + sum(w[int(v[i])] for w, (v, _) in zip(md["coef"], cols)) + float(np.dot(md["pat"], pat[i]))
    return float(1 / (1 + np.exp(-(z + float(np.dot(md.get("num", []), num))))))


def predictions(m, fr, md, win, closed):
    """(tf, open, close, region, signal, model, usual) of the next candle in each timeframe.

    model is None while one of its numeric inputs is still unknown; the page then shows `usual`.
    """
    for tf in S.TFS:
        cols, pat, ok = S.features(fr, tf)
        if not ok[-1]:                         # too little history, or no trades at all lately
            continue
        o, c, region = following(int(fr["base"]["ts"][fr[tf]["last"][-1]]) + S.M15, tf, m["session"], closed)
        num = S.numeric(fr, tf, m["session"], md[tf].get("blocks", ()), after=o)[-1]
        known = bool(np.isfinite(num).all())
        n, g, _ = np.reshape(win[f"streak|{tf}"], (-1, 3)).sum(0)
        signal = known and md[tf]["useful"] and (region < 0 or md[tf]["regions"][region][4])
        yield tf, o, c, region, int(signal), predict(md[tf], cols, pat, num) if known else None, float(g / n) if n else .5


def step(ms, res, now=None, asof=None):
    """Score what has closed, write down the next candles, and refresh web/record.js data.

    asof: when the bars in `ms` were read (ms UTC). A row's `made` is that time, since nothing later went
    into it; a slow model refit between the reading and the writing then does not make the row late."""
    closed = holidays()
    with closing(sqlite3.connect(DB)) as con, con:
        con.execute(TABLE)
        for x in ms:
            m, bars, stop = x["m"], x["srcs"][0][1], x["srcs"][0][5]
            fr = frames(bars, m["session"], closed[m["session"]], stop)
            for tf, o in con.execute("SELECT tf, open FROM prediction WHERE market=? AND c IS NULL AND close<=?", (m["id"], stop)).fetchall():
                f = fr[tf]
                i = np.searchsorted(f["t"], o)
                if i < len(f["t"]) and f["t"][i] == o:
                    con.execute("UPDATE prediction SET o=?, c=? WHERE market=? AND tf=? AND open=?",
                                (float(f["o"][i]), float(f["c"][i]), m["id"], tf, o))
            md = res["model"]["BTC" if m["id"] == "BTC" else "rest"]
            for tf, o, c, *rest in predictions(m, fr, md, res["win"][m["id"]]["all"], closed[m["session"]]):
                made = asof if asof is not None else int(time.time() * 1000) if now is None else now
                if made < c and o - made <= EARLY:     # earlier, the model may still change before the open
                    con.execute("INSERT OR IGNORE INTO prediction VALUES (?,?,?,?,?,?,?,?,?,NULL,NULL)", (m["id"], tf, o, c, made, *rest))
        now = int(time.time() * 1000) if now is None else now
        return summary(con, now) | dict(written=now)


def summary(con, now):
    """What the page needs. groups: market, tf, region, signal, at least 5 points from 50%, then
    candles, right guesses, expected right guesses, return along the guess (bps), flat candles.

    Only rows written by ON_TIME after the open count there; the later ones (after a restart, say)
    are in `late`: [rows, scored candles that moved, right guesses]."""
    groups = con.execute(f"""SELECT market, tf, region, signal, signal AND abs(p - .5) >= .05 mark, sum(col != 0),
        sum(col != 0 AND (col > 0) = (p > .5)), round(sum((col != 0) * max(p, 1 - p)), 2),
        round(sum((col != 0) * (CASE WHEN p > .5 THEN 1 ELSE -1 END) * (c / o - 1) * 1e4), 1), sum(col = 0)
        FROM ({SHOWN}) WHERE c IS NOT NULL AND made - open <= {ON_TIME} GROUP BY market, tf, region, signal, mark""").fetchall()
    late = con.execute(f"""SELECT count(*), coalesce(sum(c IS NOT NULL AND col != 0), 0),
        coalesce(sum(c IS NOT NULL AND col != 0 AND (col > 0) = (p > .5)), 0) FROM ({SHOWN}) WHERE made - open > {ON_TIME}""").fetchone()
    last = con.execute(f"""SELECT market, tf, open, close, region, signal, round(p, 4), col FROM (
        SELECT *, row_number() OVER (PARTITION BY market, tf ORDER BY open DESC) k FROM ({SHOWN})
        WHERE c IS NOT NULL OR close > ?) WHERE k <= 24 ORDER BY open DESC, market""", (now,)).fetchall()
    first, end, n = con.execute("SELECT min(open), max(open), count(*) FROM prediction WHERE market='BTC' AND tf='15m'").fetchone()
    since, = con.execute("SELECT min(made) FROM prediction").fetchone()
    return dict(since=since, kept=n / ((end - first) / S.M15 + 1) if n else None, groups=groups, last=last, late=list(late))


HEAD = "market,tf,open,close,made,region,signal,model,usual,o,c"
COLS = HEAD.split(",")
INTS = {"open", "close", "made", "region", "signal"}
FIXED = ("close", "made", "region", "signal", "model", "usual")   # never change once written
NUMBER = re.compile(r"-?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?|-?inf|nan")
DAYFILE = "[0-9][0-9][0-9][0-9]/[0-9][0-9]/[0-9][0-9].csv"


class Refused(Exception):
    """Export stopped: the day files hold rows the database lost or changed."""


class Malformed(Exception):
    """A day file is not in the form export writes."""


def cell(col, v):
    """Text of one value; repr() gives the shortest text that reads back as the same float."""
    return "" if v is None else v if col in ("market", "tf") else str(int(v)) if col in INTS else repr(float(v))


def day(open_):
    return time.strftime("%Y/%m/%d.csv", time.gmtime(open_ // 1000))


def day_files(folder):
    return sorted(Path(folder).glob(DAYFILE)) if Path(folder).is_dir() else []


def read_day(path):
    """Rows of one day file as tuples in COLS order, every value checked for its type."""
    raw = path.read_bytes()
    try:
        lines = raw.decode("utf-8").split("\n")
    except UnicodeDecodeError as e:
        raise Malformed(f"{path} line {raw[:e.start].count(b'\n') + 1}: not UTF-8")
    if lines[0] != HEAD:
        raise Malformed(f"{path} line 1: the header is not {HEAD}")
    if lines[-1] != "":
        raise Malformed(f"{path} line {len(lines)}: no line end after the last row")
    rows = []
    for n, line in enumerate(lines[1:-1], 2):
        f = line.split(",")
        if len(f) != len(COLS):
            raise Malformed(f"{path} line {n}: {len(f)} columns, not {len(COLS)}")
        row = []
        for col, v in zip(COLS, f):
            if col in ("market", "tf"):
                ok = v != ""
            elif col in INTS:
                ok = re.fullmatch(r"-?\d+", v)
            else:                              # model, o and c are empty while unknown
                ok = NUMBER.fullmatch(v) or v == "" and col != "usual"
            if not ok:
                raise Malformed(f"{path} line {n}: {col} is {v!r}")
            row.append(v if col in ("market", "tf") else int(v) if col in INTS else float(v) if v else None)
        rows.append(tuple(row))
    return rows


def logged():
    """Every row of the database, sorted the way the day files are."""
    if not DB.exists():
        return []
    with closing(sqlite3.connect(DB)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name='prediction'").fetchone():
            return []
        rows = con.execute(f"SELECT {HEAD} FROM prediction").fetchall()
    return sorted(rows, key=lambda r: (r[2], r[0], r[1]))


def export(folder):
    """Write the log as day files; only the days whose text changes are rewritten.

    The files are the published log and may only grow: when one holds a row the database lost or
    changed (other than a score filled in), nothing is written. -> (files, rows, new, newly scored)"""
    folder = Path(folder)
    rows = logged()
    have = {r[:3]: r for r in rows}
    old, bad = {}, []
    for path in day_files(folder):
        for r in read_day(path):
            old[r[:3]] = r
            now = have.get(r[:3])
            where = f"{path.relative_to(folder).as_posix()} {' '.join(map(str, r[:3]))}"
            if now is None:
                bad.append(f"{where}: missing from the database")
                continue
            moved = [c for i, c in enumerate(COLS) if c in FIXED and cell(c, r[i]) != cell(c, now[i])
                     or c in ("o", "c") and r[i] is not None and cell(c, r[i]) != cell(c, now[i])]
            if moved:
                bad.append(f"{where}: {', '.join(moved)} changed")
    if bad:
        raise Refused("\n".join([f"{len(bad)} rows of the day files would be lost or changed; nothing written"]
                                + ["  " + b for b in bad[:20]] + (["  ..."] if len(bad) > 20 else [])))
    days = {}
    for r in rows:
        days.setdefault(day(r[2]), []).append(",".join(cell(c, v) for c, v in zip(COLS, r)))
    written = 0
    for name, lines in days.items():
        path, text = folder / name, "\n".join([HEAD, *lines, ""]).encode("utf-8")
        if path.exists() and path.read_bytes() == text:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(text)
        os.replace(tmp, path)
        written += 1
    scored = sum(r[-1] is None and have[k][-1] is not None for k, r in old.items())
    return written, len(rows), len(have.keys() - old.keys()), scored


def import_(folder):
    """Add the rows of the day files that the database lacks, and fill in scores it lacks.

    Nothing else of a row already there changes; one that differs is counted as a conflict and left
    alone. Every file is read and checked before the database is touched; all of it is one
    transaction. -> (rows read, added, scores filled, conflicts), None when there is nothing to read."""
    files = day_files(folder)
    if not files:
        return None
    rows = [r for path in files for r in read_day(path)]
    DB.parent.mkdir(parents=True, exist_ok=True)
    added = filled = clash = 0
    with closing(sqlite3.connect(DB)) as con, con:
        con.execute(TABLE)
        for r in rows:
            now = con.execute(f"SELECT {HEAD} FROM prediction WHERE market=? AND tf=? AND open=?", r[:3]).fetchone()
            if now is None:
                con.execute("INSERT INTO prediction VALUES (?,?,?,?,?,?,?,?,?,?,?)", r)
                added += 1
            elif any(cell(c, r[i]) != cell(c, now[i]) for i, c in enumerate(COLS) if c in FIXED):
                clash += 1
            elif now[-1] is None and r[-1] is not None:
                con.execute("UPDATE prediction SET o=?, c=? WHERE market=? AND tf=? AND open=?", (*r[-2:], *r[:3]))
                filled += 1
    return len(rows), added, filled, clash


def main(argv):
    """0: done; 2: wrong use; 3: export refused, the log would shrink; 4: a malformed day file."""
    if len(argv) != 2 or argv[0] not in ("export", "import"):
        print("usage: python record.py export|import DIR", file=sys.stderr)
        return 2
    what, folder = argv
    try:
        if what == "export":
            print("export: %d files written, %d rows in the log, %d new, %d newly scored" % export(folder), flush=True)
        else:
            got = import_(folder)
            print("import: nothing to read" if got is None else
                  "import: %d rows read, %d added, %d scores filled, %d conflicts" % got, flush=True)
    except Refused as e:
        print(f"export: refused, {e}", flush=True)
        return 3
    except Malformed as e:
        print(f"{what}: malformed day file, nothing changed: {e}", flush=True)
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
