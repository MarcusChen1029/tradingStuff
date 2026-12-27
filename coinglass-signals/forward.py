"""Forward log of the three frozen cells (plan: FORWARD.md). Stateless: every run rebuilds all trades from
Binance's public archive with backtest.py and merges them into an append-only log.

Usage: python forward.py --out DIR [--start 2026-12-28] [--end YYYY-MM-DD] [--anchor 2026-07-01] [--no-fetch]
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import pathlib
import sys

import numpy as np
import pandas as pd

import backtest as bt
import fetch_data as fd

HERE = pathlib.Path(__file__).parent
RULES = "2c644860b64f3afeae9245037682ff22d8c9ddbb227a3e7b3cb6ae380230c36b"  # backtest.py, LF line ends
CELLS = [("B long 4h X2", "B", 1, "X2"), ("B short 4h X2", "B", -1, "X2"), ("C long 4h X1", "C", 1, "X1")]
LABEL = {"B long 4h X2": "B 做多", "B short 4h X2": "B 做空", "C long 4h X1": "C 做多"}
VERDICTS = [dt.date(2027, 12, 28), dt.date(2028, 12, 28)]
H4, DAY, MAX_LAG = 14_400_000, 86_400_000, 4
COLS = ["id", "cell", "coin", "side", "entry_utc", "entry", "stop", "target", "logged_at", "status", "exit_utc",
        "exit_reason", "bars", "R", "pct", "funding", "matured"]
KEY = ["entry", "stop", "target"]


def day_ms(d):
    return int(pd.Timestamp(d).timestamp() * 1000)


def utc(x):
    return pd.Timestamp(x, unit="ms").strftime("%Y-%m-%d %H:%M")


def fetch(anchor, end):
    """Download what is missing; returns per coin the last complete day and the end of the funding rates."""
    days = [anchor + dt.timedelta(i) for i in range((end - anchor).days + 1)]
    months = sorted({(d.year, d.month) for d in days})
    jobs = {}
    for c in bt.COINS:
        for d in days:
            jobs[c, "metrics", d] = (f"{fd.ROOT}/daily/metrics/{c}/{c}-metrics-{d}.zip", fd.RAW / c / "metrics" / f"{d}.zip")
            jobs[c, "k5", d] = (f"{fd.ROOT}/daily/klines/{c}/5m/{c}-5m-{d}.zip", fd.RAW / c / "k5" / f"{d}.zip")
        for y, m in months:
            jobs[c, "funding", (y, m)] = (f"{fd.ROOT}/monthly/fundingRate/{c}/{c}-fundingRate-{y}-{m:02}.zip",
                                          fd.RAW / c / "funding" / f"{y}-{m:02}.zip")
    with cf.ThreadPoolExecutor(32) as ex:
        got = dict(zip(jobs, ex.map(lambda j: fd.get(*j), jobs.values())))
    failed = [str(k) for k, v in got.items() if v == "failed"]
    if failed:
        sys.exit(f"{len(failed)} downloads failed: {failed[:5]}")
    ends = {}
    for c in bt.COINS:
        last = anchor - dt.timedelta(1)
        for d in days:
            if got[c, "metrics", d] == "missing" or got[c, "k5", d] == "missing":
                break
            last = d
        rates = pd.Timestamp(anchor)
        for y, m in months:
            after = pd.Timestamp(y, m, 1) + pd.offsets.MonthBegin(1)
            if got[c, "funding", (y, m)] == "missing" or after > pd.Timestamp(end) + pd.Timedelta(days=1):
                break  # the second case only happens in replays: the month was not over yet
            rates = after
        ends[c] = (last, int(rates.timestamp() * 1000))
    return ends


def build(c, last, rates):
    """Tables as fetch_data.build makes them, without the public API and cut after the last complete day."""
    stop = pd.Timestamp(last) + pd.Timedelta(days=1)
    k = fd.read(fd.RAW / c / "k5", fd.KCOLS)
    k["t"] = pd.to_datetime(k.open_time, unit="ms")
    k = k[["t", "open", "high", "low", "close", "volume", "quote_volume", "taker_buy_volume"]]
    k[k.t < stop].drop_duplicates("t").sort_values("t").to_parquet(bt.DATA / f"{c}_k5.parquet")
    m = fd.read(fd.RAW / c / "metrics")
    m["t"] = pd.to_datetime(m.create_time)
    m = m.drop(columns=["create_time", "symbol"]).apply(lambda s: s if s.name == "t" else pd.to_numeric(s, errors="coerce"))
    m[m.t <= stop].drop_duplicates("t").sort_values("t").to_parquet(bt.DATA / f"{c}_metrics.parquet")
    f = fd.read(fd.RAW / c / "funding")
    f["t"] = pd.to_datetime(f.calc_time, unit="ms").dt.floor("min")
    f = f[f.t < pd.Timestamp(rates, unit="ms")]
    f[["t", "last_funding_rate"]].drop_duplicates("t").sort_values("t").to_parquet(bt.DATA / f"{c}_funding.parquet")


def still_open(b, path, sig, side, ex, done):
    """The position backtest.trades leaves out because the data ends first: (bar index, current stop) or None."""
    t = b.t.to_numpy()
    free = int(np.searchsorted(t, done.t.iloc[-1])) + int(done.bars.iloc[-1]) - 1 if len(done) else 0
    atr, hi, lo = (b[x].to_numpy() for x in ("atr", "high", "low"))
    for i in np.flatnonzero(sig):
        if i < free or i + 1 >= len(b) or not atr[i] > 0:
            continue
        best = path["open"][i + 1, 0]
        stop = best - side * ex["stop"] * atr[i]
        for j in range(i + 1, len(b)):
            if ex["trail"]:
                best = max(best, hi[j]) if side > 0 else min(best, lo[j])
                new = best - side * ex["trail"] * atr[j]
                stop = max(stop, new) if side > 0 else min(stop, new)
        return i + 1, stop
    return None


def compute(c, ends, start):
    """All trades of one coin entered at or after `start`, and every-bar means by month for matured entries."""
    last, rates = ends
    b, path, funding = bt.load(c, 4)
    sig, t = bt.signals(b), b.t.to_numpy()
    assert t[-1] + H4 == day_ms(last) + DAY, (c, "last bar", utc(t[-1]), "last day", last)
    rows, base = [], []
    for name, rule, side, x in CELLS:
        ex = bt.EXITS[x]
        # C needs settled funding for its entry: nothing after the last official rate file is used
        n = len(b) if rule != "C" else int((t + H4 <= rates).sum())
        bb, pp = b.iloc[:n], {k: v[:n] for k, v in path.items()}
        s = sig[rule][0 if side > 0 else 1][:n]
        done = bt.trades(bb, pp, funding, s, side, ex, 4)
        run = still_open(bb, pp, s, side, ex, done)
        found = [(int(np.searchsorted(t, r.t)), r) for r in done.itertuples()] + ([(run[0], None)] if run else [])
        for e, r in found:
            if t[e] < start:
                continue
            entry, risk = path["open"][e, 0], ex["stop"] * b.atr.iloc[e - 1]
            row = dict(id=f"{name}|{c}|{utc(t[e])}", cell=name, coin=c, side="long" if side > 0 else "short",
                       entry_utc=utc(t[e]), entry=entry, stop=entry - side * risk,
                       target=entry + side * ex["target"] * b.atr.iloc[e - 1] if ex["target"] else np.nan,
                       matured=bool(e + ex["bars"] <= n))
            if r is None:
                move = side * (bb.close.iloc[-1] / entry - 1)
                row |= dict(status="open", bars=n - e, R=move * entry / risk, pct=move * 100, funding="none")
            else:
                out = t[e] + r.bars * H4  # end of the 4h bar in which the trade ended
                row |= dict(status="closed", exit_utc=utc(out), exit_reason=r.why, bars=r.bars, R=r.R, pct=r.pct * 100,
                            funding="final" if out < rates else "provisional")
            rows.append(row)
        ok = (t[:n] >= start) & (np.arange(n) + ex["bars"] <= n)
        for k in range(130):  # staggered, so that every bar is entered once
            every = np.zeros(n, bool)
            every[k::130] = True
            d = bt.trades(bb, pp, funding, every, side, ex, 4)
            d = d[np.isin(d.t, t[:n][ok])]
            base += [(name, c, utc(a)[:7], r_) for a, r_ in zip(d.t, d.R)]
    return rows, base


def merge(old, new, seen, now):
    """Keep what was logged. Entry facts and final results never change; differences are returned."""
    diffs, rows, fresh = [], [], {r["id"]: r for r in new}
    note = lambda i, what, a, z: diffs.append(dict(found_at=now, id=i, what=what, logged=a, recomputed=z))
    differ = lambda a, z: not (pd.isna(a) and pd.isna(z)) and not np.isclose(a, z, rtol=1e-6, atol=1e-9)
    for r in old.to_dict("records"):
        n = fresh.pop(r["id"], None)
        if n is None:
            note(r["id"], "signal no longer found", r["entry_utc"], "")
        else:
            for k in KEY:
                if differ(r[k], n[k]):
                    note(r["id"], k, r[k], n[k])
            if r["status"] == "closed" and (r["exit_utc"] != n.get("exit_utc") or (r["funding"] == "final" and differ(r["R"], n["R"]))):
                note(r["id"], "result", f"{r['exit_utc']} {r['R']:.4f}", f"{n.get('exit_utc')} {n['R']:.4f}")
            elif r["funding"] != "final":
                r |= {k: n.get(k, np.nan) for k in COLS if k not in KEY + ["logged_at"]}
            else:
                r["matured"] = n["matured"]
        rows.append(r)
    for r in fresh.values():
        if day_ms(r["entry_utc"]) < seen.get(f"{r['cell']}|{r['coin']}", 0):
            note(r["id"], "signal appeared late", "", r["entry_utc"])
        rows.append(r | {"logged_at": now})
    d = pd.DataFrame(rows, columns=COLS)
    return d.sort_values(["entry_utc", "id"]).reset_index(drop=True), diffs


def judge(d, base):
    """Score of the matured closed trades of one cell, with the every-bar mean of the same coin and month."""
    d = d[(d.status == "closed") & d.matured.astype(bool)].copy()
    s = dict(n=len(d))
    if len(d):
        d["t"] = [day_ms(x) for x in d.entry_utc]
        s |= dict(R=float(d.R.mean()), win=float((d.pct > 0).mean() * 100),
                  every=float(np.mean([base.get((r.coin, r.entry_utc[:7]), np.nan) for r in d.itertuples()])),
                  t=bt.score(d).get("t"))
    return s


def verdict(x, base, today):
    """Only what had matured on the last verdict date counts, so the answer does not move between the two dates."""
    passed = [v for v in VERDICTS if v <= today]
    if not passed:
        return f"未到判定日（{VERDICTS[0]}）"
    hold = {n: bt.EXITS[e]["bars"] * H4 for n, _, _, e in CELLS}
    x = x[[day_ms(t) + hold[n] <= day_ms(passed[-1]) for t, n in zip(x.entry_utc, x.cell)]]
    s = judge(x, base)
    per_coin = x[(x.status == "closed") & x.matured.astype(bool)].groupby("coin").R.mean()
    if not s["n"]:
        return "證據不足（沒有交易）"
    if s["R"] <= 0:
        return "沒通過"
    if (s["t"] or 0) >= 2 and s["R"] > s["every"] and (per_coin > 0).sum() >= 4:
        return "通過"
    return "證據不足"


def report(d, base, ends, start, diffs, today):
    f = lambda x, p="{:+.2f}R": "–" if x is None or pd.isna(x) else p.format(x)
    num = lambda x: f"{x:.6g}"
    price, rates = min(e[0] for e in ends.values()), min(e[1] for e in ends.values())
    out = ["# Coinglass 規則往後記錄", "",
           f"起算 {utc(start)} UTC。價格資料到 **{price}**，官方資金費率到 {utc(rates - DAY)[:10]}（每月 1 日更新，C 只能算到這天）。",
           "規則、記法與判定標準：main 分支的 `coinglass-signals/FORWARD.md`。這不是交易建議。", "",
           "## 成績（只算已滿期的交易）", "",
           "| 規則 | 已記錄 | 進行中 | 已滿期 | 平均 | 勝率 | t | 每根都進場 | 判定 |", "|---|---|---|---|---|---|---|---|---|"]
    lines = []
    for name, *_ in CELLS:
        x = d[d.cell == name]
        b = base.get(name, {})
        s = judge(x, b)
        done = x[(x.status == "closed") & x.matured.astype(bool)]
        by = done.groupby("coin").R.agg(["mean", "count"])
        out.append(f"| {LABEL[name]} | {len(x)} | {(x.status == 'open').sum()} | {s['n']} | {f(s.get('R'))} | {f(s.get('win'), '{:.0f}%')} | "
                   f"{f(s.get('t'), '{:.2f}')} | {f(s.get('every'))} | {verdict(x, b, today)} |")
        lines.append(f"| {LABEL[name]} | " + " | ".join(
            f"{by['mean'][c]:+.2f}R ({by['count'][c]})" if c in by.index else "–" for c in bt.COINS) + " |")
    out += ["", "## 各幣平均（括號為筆數）", "", "| 規則 | " + " | ".join(c[:-4] for c in bt.COINS) + " |", "|---" * 7 + "|", *lines]
    out += ["", "## 最近 40 筆", "", "| 進場 UTC | 規則 | 幣 | 進場價 | 止損 | 狀態 | 結果 | 記錄時間 |", "|---|---|---|---|---|---|---|---|"]
    why = {"stop": "止損", "target": "目標", "time": "到期"}
    for r in d.iloc[::-1].head(40).itertuples():
        state = "進行中" if r.status == "open" else f"{r.exit_utc} {why[r.exit_reason]}出場"
        tag = "（未實現）" if r.status == "open" else "（暫定）" if r.funding == "provisional" else ""
        out.append(f"| {r.entry_utc} | {LABEL[r.cell]} | {r.coin[:-4]} | {num(r.entry)} | {num(r.stop)} | {state} | {r.R:+.2f}R{tag} | {r.logged_at} |")
    if d.empty:
        out.append("| 還沒有訊號 | | | | | | | |")
    out += ["", f"重算出入：{diffs} 筆" + ("（見 `discrepancies.csv`）" if diffs else "") + "。"]
    return "\n".join(out) + "\n"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--start", default="2026-12-28")
    p.add_argument("--end", default="")
    p.add_argument("--anchor", default="2026-07-01")
    p.add_argument("--no-fetch", action="store_true", help="tests only: use the zips on disk")
    a = p.parse_args()
    if hashlib.sha256((HERE / "backtest.py").read_bytes().replace(b"\r\n", b"\n")).hexdigest() != RULES:
        sys.exit("backtest.py has changed: the rules of the forward test are frozen")
    now = dt.datetime.now(dt.timezone.utc)
    bt.DATA, fd.RAW = HERE / "data" / "forward", HERE / "data" / "forward" / "raw"
    bt.DATA.mkdir(parents=True, exist_ok=True)
    end = dt.date.fromisoformat(a.end) if a.end else now.date() - dt.timedelta(1)
    if a.no_fetch:
        fd.get = lambda url, dest: "have" if dest.exists() else "missing"
    ends = fetch(dt.date.fromisoformat(a.anchor), end)
    late = {c: str(e[0]) for c, e in ends.items() if (end - e[0]).days >= MAX_LAG}
    if late:
        sys.exit(f"archive is more than {MAX_LAG} days behind: {late}")
    start, rows, base = day_ms(a.start), [], []
    for c in bt.COINS:
        build(c, *ends[c])
        r, m = compute(c, ends[c], start)
        rows, base = rows + r, base + m
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    log, state, dif = out / "signals.csv", out / "state.json", out / "discrepancies.csv"
    old = pd.read_csv(log) if log.exists() else pd.DataFrame(columns=COLS)
    seen = json.loads(state.read_text())["seen"] if state.exists() else {}
    d, diffs = merge(old, rows, seen, now.strftime("%Y-%m-%d %H:%M"))
    known = pd.read_csv(dif) if dif.exists() else pd.DataFrame(columns=["found_at", "id", "what", "logged", "recomputed"])
    have = set(zip(known.id, known.what))
    diffs = [x for x in diffs if (x["id"], x["what"]) not in have]
    if diffs:
        known = pd.DataFrame(known.to_dict("records") + diffs)
        known.to_csv(dif, index=False, lineterminator="\n")
    d.to_csv(log, index=False, lineterminator="\n")
    # entries of the first bar after the data are known only with the next file
    seen = {f"{n}|{c}": min(e[1], day_ms(e[0]) + DAY) if r == "C" else day_ms(e[0]) + DAY
            for n, r, *_ in CELLS for c, e in ends.items()}
    state.write_text(json.dumps(dict(seen=seen, start=a.start, rules=RULES), indent=1) + "\n", encoding="utf-8")
    b = pd.DataFrame(base, columns=["cell", "coin", "m", "R"]).groupby(["cell", "coin", "m"]).R.mean()
    means = {}
    for (n, c, m), v in b.items():
        means.setdefault(n, {})[c, m] = float(v)
    (out / "STATUS.md").write_text(report(d, means, ends, start, len(known), now.date()), encoding="utf-8", newline="\n")
    print("data to", {c: str(e[0]) for c, e in ends.items()}, "| logged", len(d), "| new", len(d) - len(old), "| differences", len(diffs))


if __name__ == "__main__":
    main()
