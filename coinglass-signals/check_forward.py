"""Replays the past day by day through forward.py and compares with the full backtest (needs data/cells.pkl).
Usage: python check_forward.py"""
import pickle
import subprocess
import sys

import pandas as pd

import backtest as bt
import forward as fw

START, OUT = "2026-10-01", bt.HERE / "data" / "forward" / "replay"
FILES = ["signals.csv", "state.json", "discrepancies.csv", "STATUS.md"]


def step(end, fetch):
    cmd = [sys.executable, "forward.py", "--out", str(OUT), "--start", START, "--end", end] + ([] if fetch else ["--no-fetch"])
    r = subprocess.run(cmd, cwd=bt.HERE, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout.strip()


if __name__ == "__main__":
    for f in FILES:
        (OUT / f).unlink(missing_ok=True)
    # first the whole span (downloads), then forget the log and grow it in steps
    print(step("2026-12-25", True))
    whole = pd.read_csv(OUT / "signals.csv")
    for f in FILES:
        (OUT / f).unlink(missing_ok=True)
    for end in ["2026-10-05", "2026-10-13", "2026-10-31", "2026-11-04", "2026-11-05", "2026-11-19", "2026-11-30", "2026-12-04",
                "2026-12-05", "2026-12-06", "2026-12-16", "2026-12-25", "2026-12-25"]:
        print(end, step(end, False))
        x = pd.read_csv(OUT / "signals.csv")
        c = x[x.cell.str.startswith("C")]
        print("   C rows", len(c), "| provisional", (x.funding == "provisional").sum(), "| final", (x.funding == "final").sum())
        assert end >= "2026-11-30" or c.empty, "C logged before November's rates existed"
    grown = pd.read_csv(OUT / "signals.csv")
    assert not (OUT / "discrepancies.csv").exists(), (OUT / "discrepancies.csv").read_text()
    pd.testing.assert_frame_equal(whole.drop(columns="logged_at"), grown.drop(columns="logged_at"))
    cells, bad, n = pickle.loads((bt.DATA / "cells.pkl").read_bytes()), 0, 0
    for name, rule, *_ in fw.CELLS:
        want = cells[name]
        stop = "2026-12-01" if rule == "C" else "2026-12-26"  # no official rates for December yet
        want = want[(want.t >= fw.day_ms(START)) & (want.t < fw.day_ms(stop))]
        got = grown[(grown.cell == name) & (grown.status == "closed")].set_index("id")
        for r in want.itertuples():
            i = f"{name}|{r.coin}|{fw.utc(r.t)}"
            if i not in got.index:
                bad += 1
                print("missing", i)
                continue
            g, n = got.loc[i], n + 1
            tol = 1e-9 if g.funding == "final" else 0.1
            if g.bars != r.bars or g.exit_reason != r.why or abs(g.R - r.R) > tol:
                bad += 1
                print("differs", i, g.bars, r.bars, g.R, r.R, g.funding)
        extra = len(got) - len(want)
        bad += extra != 0
        print(name, "backtest", len(want), "forward", len(got), "still open", (grown[grown.cell == name].status == "open").sum())
    print("compared", n, "problems", bad)
    # planted faults: a changed entry, a changed final result, an invented signal and a deleted one must all be reported
    p = grown.copy()
    f = p.index[p.funding == "final"]
    p.loc[f[0], "entry"] *= 1.001
    p.loc[f[1], "R"] += 0.5
    gone = p.loc[f[2], "id"]
    p = p.drop(f[2])
    fake = p.loc[[f[3]]].assign(id="invented")
    pd.concat([p, fake]).to_csv(OUT / "signals.csv", index=False)
    step("2026-12-25", False)
    found = pd.read_csv(OUT / "discrepancies.csv")
    print(found[["id", "what"]].to_string())
    want = {(p.loc[f[0], "id"], "entry"), (p.loc[f[1], "id"], "result"), (gone, "signal appeared late"), ("invented", "signal no longer found")}
    bad += set(zip(found.id, found.what)) != want
    kept = pd.read_csv(OUT / "signals.csv").set_index("id")
    bad += abs(kept.entry[p.loc[f[0], "id"]] - p.loc[f[0], "entry"]) > 1e-9  # the logged value stays
    print("after planted faults, problems", bad)
    sys.exit(bool(bad or not n))
