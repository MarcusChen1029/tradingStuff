"""Replays October-December 2026 step by step through yt_forward.py and compares with the backtests; then plants faults."""
import pathlib, shutil, subprocess, sys
import numpy as np, pandas as pd
import crypto as C, daily as D, yt_forward as Y
OUT, START = Y.HERE / "data" / "replay", "2026-10-01"

def step(now, out=OUT):
    r = subprocess.run([sys.executable, "yt_forward.py", "--out", str(out), "--start", START, "--now", now], cwd=Y.HERE, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout.strip()

if __name__ == "__main__":
    shutil.rmtree(OUT, ignore_errors=True)
    for now in ["2026-10-06 09:30", "2026-10-06 21:30", "2026-10-06 23:00", "2026-10-20 14:00", "2026-11-02 09:30", "2026-11-05 20:00", "2026-11-06 23:30",
                "2026-11-18 09:30", "2026-12-01 09:30", "2026-12-05 09:30", "2026-12-12 23:30", "2026-12-24 20:00", "2026-12-26 09:30", "2026-12-26 09:30"]:
        print(now, "|", step(now))
    s = pd.read_csv(OUT / "signals.csv")
    assert not (OUT / "discrepancies.csv").exists(), (OUT / "discrepancies.csv").read_text()
    whole = OUT.parent / "replay_whole"
    shutil.rmtree(whole, ignore_errors=True)
    step("2026-12-26 09:30", whole)
    a, b = (x.drop(columns="logged_at").set_index("id").sort_index() for x in (s, pd.read_csv(whole / "signals.csv")))
    b = b[b.index.isin(a.index)]
    pd.testing.assert_frame_equal(a, b, rtol=1e-5)
    print("grown log = one run, rows", len(a))
    bad = n = 0
    ref = D.run()
    for cell, (rule, sym) in Y.DAILY.items():
        want = {f"{cell}|{x:%Y-%m-%d}": p * 100 for x, _, _, p in ref[f"{rule} {sym}"][2] if x >= pd.Timestamp(START)}
        got = s[(s.cell == cell) & (s.entry_utc >= START)].set_index("id").pct
        n += len(want); bad += len(set(want) ^ set(got.index)) + sum(abs(got[k] - v) > 0.01 for k, v in want.items() if k in got)
        r = pd.read_csv(OUT / "daily.csv", index_col=0, parse_dates=True)[cell].dropna()
        w = ref[f"{rule} {sym}"][0][START:]
        bad += len(r) != len(w) or not np.allclose(r, w, atol=1e-5)
        print(cell, "trades", len(want), "| days", len(r), "sum %.3f%% vs %.3f%%" % (r.sum() * 100, w.sum() * 100))
    days = {}
    for c in Y.COINS:
        _, o, tr, _ = C.one(c)
        days[c] = o["S6+O2"]
        want = {f"S6+O2|{c}|{x.strftime(Y.FMT)}": p * 100 for x, _, p in tr["S6+O2"] if x >= pd.Timestamp("2026-11-01 04:00")}
        got = s[(s.symbol == c) & (s.entry_utc >= "2026-11-01 04:00")].set_index("id")
        n += len(want); x = set(want) ^ set(got.index); bad += len(x)
        far = [k for k, v in want.items() if k in got.index and abs(got.pct[k] - v) > (0.005 if got.funding[k] == "final" else 0.3)]
        bad += len(far)
        if x or far: print("differs", c, x, far)
    r = pd.read_csv(OUT / "daily.csv", index_col=0, parse_dates=True)["S6+O2"]["2026-11-25":].dropna()
    print("crypto days from 11-25: sum %.3f%% vs %.3f%%" % (r.sum() * 100, pd.DataFrame(days).mean(axis=1)[r.index].sum() * 100))
    print("trades compared", n, "| problems", bad)
    # planted faults: each must be reported
    base = pd.read_csv(OUT / "signals.csv")
    for what, edit in (("price changed", lambda x: x.assign(entry=x.entry.where(x.index != 0, x.entry * 1.001))), ("signal removed", lambda x: x.drop(index=3)),
                       ("invented signal", lambda x: pd.concat([x, x.iloc[[0]].assign(id="SPY D4|2026-10-07")])),
                       ("result changed", lambda x: x.assign(pct=x.pct.where(~((x.funding == "final") & (x.status == "closed")), x.pct + 1)))):
        t = OUT.parent / "fault"
        shutil.rmtree(t, ignore_errors=True); shutil.copytree(OUT, t)
        edit(base).to_csv(t / "signals.csv", index=False)
        step("2026-12-26 09:30", t)
        f = t / "discrepancies.csv"
        print("planted:", what, "->", pd.read_csv(f).what.value_counts().to_dict() if f.exists() else "NOT REPORTED")
