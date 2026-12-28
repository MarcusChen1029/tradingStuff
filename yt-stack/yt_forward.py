"""Forward log of the five rules that passed (plan: FORWARD.md). Every run recomputes all trades and merges them
into an append-only log. The 4-hour crypto bars are kept in the log folder, so only new days are downloaded.

Usage: python yt_forward.py --out DIR [--start 2026-12-29] [--now "YYYY-MM-DD HH:MM"]
"""
import argparse, concurrent.futures as cf, datetime as dt, hashlib, io, json, pathlib, sys, time, urllib.request, zipfile
from zoneinfo import ZoneInfo
import numpy as np, pandas as pd
import crypto as C, daily as D, engine as E   # crypto.py puts coinglass-signals on the path
import fetch_data as fd

HERE = pathlib.Path(__file__).parent
RULES = "253346ca965c060e5bb8498f7dec8cec844bf17ad3ed3d01fd7b79d92d705f19"
COINS = [c for c in C.OLD + C.NEW if c not in ("LUNAUSDT", "MATICUSDT", "FTMUSDT", "EOSUSDT", "LRCUSDT")]
DAILY = {"QQQ D3": ("D3", "QQQ"), "SPY D3+F": ("D3+F", "SPY"), "SPY D4": ("D4", "SPY"), "SPY T1": ("T1", "SPY")}
LABEL = {"QQQ D3": "QQQ 急跌反彈", "SPY D3+F": "SPY 急跌反彈（SMA200 之上）", "SPY D4": "SPY 週一收低", "SPY T1": "SPY SMA225 趨勢",
         "S6+O2": "加密貨幣 均線交叉＋散戶在對面"}
VERDICTS = [pd.Timestamp("2027-12-28"), pd.Timestamp("2028-12-28")]
ANCHOR, FIRST, MAX_LAG = pd.Timestamp("2026-07-01"), pd.Timestamp("2026-11-01"), 4
DAILY_FROM = pd.Timestamp("2024-01-01")
H4, DAY = pd.Timedelta(hours=4), pd.Timedelta(days=1)
COLS = ["id", "cell", "symbol", "entry_utc", "entry", "size", "logged_at", "status", "exit_utc", "exit", "pct", "funding"]
FMT = "%Y-%m-%d %H:%M"


def rules_hash():
    h = hashlib.sha256()
    for f in (HERE / "engine.py", HERE / "daily.py", HERE / "crypto.py", HERE.parent / "coinglass-signals" / "backtest.py"):
        h.update(f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


# ---------- daily: SPY and QQQ ----------
def yahoo(s, now):
    """Finished daily bars, adjusted for dividends as in daily.py, plus the unadjusted open."""
    u = f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?period1={int(DAILY_FROM.timestamp())}&period2={int(now.timestamp()) + 86400}&interval=1d&events=div"
    for i in range(6):
        try:
            r = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=60))["chart"]["result"][0]
            break
        except Exception as e:
            if i == 5:
                sys.exit(f"Yahoo {s}: {e}")
            time.sleep(10 * (i + 1))
    q = r["indicators"]["quote"][0]
    d = pd.DataFrame({k: q[k] for k in ("open", "high", "low", "close")}, index=pd.to_datetime(r["timestamp"], unit="s").normalize(), dtype=float)
    d["adj"] = pd.Series(r["indicators"]["adjclose"][0]["adjclose"], d.index, dtype=float) / d.close
    ny = now.tz_localize("UTC").tz_convert(ZoneInfo("America/New_York")).tz_localize(None)
    d = d[[ny >= t + pd.Timedelta(hours=17) for t in d.index]]          # the running session is not finished
    d = d[~d.index.duplicated(keep="last")]
    if d.isna().any().any():
        sys.exit(f"Yahoo {s}: empty values on {list(d.index[d.isna().any(axis=1)].date)}")
    if (ny.normalize() - d.index[-1]).days > MAX_LAG + 1:
        sys.exit(f"Yahoo {s}: last day is {d.index[-1].date()}")
    raw = d.open.copy()
    for k in ("open", "high", "low", "close"):
        d[k] *= d.adj
    d["high"], d["low"] = d[["open", "high", "close"]].max(axis=1), d[["open", "low", "close"]].min(axis=1)
    return d[["open", "high", "low", "close"]], raw


def daily_cells(now, start):
    rows, curve, plan = [], {}, []
    data = {s: yahoo(s, now) for s in ("QQQ", "SPY")}
    for cell, (rule, s) in DAILY.items():
        b, raw = data[s]
        g = D.rules(b)[rule]
        days = np.r_[0, np.diff(b.index.values).astype("timedelta64[D]").astype(int)] * 0.0003
        go = lambda cost, fund: E.sim(b, g["le"], None, g["lx"], None, cost, bars=g.get("bars"), fund=fund, first=226)
        r, expo, tr = go(0.0002, None)
        curve[cell] = pd.Series(r, b.index)[start:]
        curve[cell + " perp"] = pd.Series(go(0.0007, days)[0], b.index)[start:]
        curve[cell + " hold"] = b.close.pct_change()[start:]
        last = len(b) - 1
        is_open = bool(expo[last] > 0)
        for n, (a, z, _, p, q) in enumerate(tr):
            live = is_open and n == len(tr) - 1
            if live or b.index[z] >= start:
                rows.append(dict(id=f"{cell}|{b.index[a]:%Y-%m-%d}", cell=cell, symbol=s, entry_utc=f"{b.index[a]:%Y-%m-%d}", entry=raw.iloc[a], size=1.0,
                                 status="open" if live else "closed", exit_utc="" if live else f"{b.index[z]:%Y-%m-%d}",
                                 exit=np.nan if live else raw.iloc[z], pct=p * 100, funding="final"))
        le, lx = bool(g["le"].iloc[last]), bool(g["lx"].iloc[last])
        held = last + 1 - tr[-1][0] if is_open else 0
        out = is_open and (lx or bool(g.get("bars") and held >= g["bars"]))
        act = ("續抱（到期但又有新訊號）" if out and le and not lx else "**出場**" if out else "續抱") if is_open else "**買進**" if le else "不動，沒有部位"
        plan.append(f"| {LABEL[cell]} | {b.index[last]:%Y-%m-%d} | {act} |")
    return rows, pd.DataFrame(curve), plan, data["SPY"][0].index[-1]


# ---------- crypto: 4-hour bars ----------
def table(path, names=None):
    z = zipfile.ZipFile(path)
    text = z.read(z.namelist()[0]).decode()
    head = 0 if text[:1].isalpha() else None
    return pd.read_csv(io.StringIO(text), header=head, names=names if head is None else None)


def day_bars(c, day, raw):
    """Six 4-hour bars of one day with the crowd ratio as backtest.load reads it; None if the day is not there."""
    k = table(raw / c / "k5" / f"{day:%Y-%m-%d}.zip", fd.KCOLS)
    if not k.volume.sum() > 0:
        return None                                        # flat files after a delisting
    k.index = pd.to_datetime(k.open_time, unit="ms")
    k = k.reindex(pd.date_range(day, periods=288, freq="5min"))
    k["close"] = k.close.ffill()
    for x in ("open", "high", "low"):
        k[x] = k[x].fillna(k.close)
    b = k.resample("4h").agg(dict(open="first", high="max", low="min", close="last"))
    b["lsr"] = np.nan
    p = raw / c / "metrics" / f"{day:%Y-%m-%d}.zip"
    if p.exists():
        m = table(p)
        m = m.assign(t=pd.to_datetime(m.create_time)).sort_values("t")
        m = m[pd.to_numeric(m.sum_open_interest, errors="coerce") > 0]
        for t in b.index:
            x = m[(m.t <= t + H4 - pd.Timedelta(minutes=5)) & (m.t >= t + H4 - pd.Timedelta(minutes=65))]
            if len(x) and float(x.count_long_short_ratio.iloc[-1]) > 0:
                b.loc[t, "lsr"] = float(x.count_long_short_ratio.iloc[-1])
    return b.rename_axis("t").reset_index().assign(coin=c)


def crypto_bars(out, end, raw):
    """Bars kept in out/bars/YYYY-MM.csv plus every newer day of the archive. Returns bars and the end per coin."""
    files = sorted((out / "bars").glob("*.csv"))
    old = pd.concat([pd.read_csv(f, parse_dates=["t"]) for f in files]) if files else pd.DataFrame(columns=["coin", "t", "open", "high", "low", "close", "lsr"])
    have = old.groupby("coin").t.max().dt.normalize() if len(old) else {}
    jobs = {}
    for c in COINS:
        for d in pd.date_range(have[c] + DAY if c in have else ANCHOR, end):
            jobs[c, "k5", d] = f"{fd.ROOT}/daily/klines/{c}/5m/{c}-5m-{d:%Y-%m-%d}.zip"
            jobs[c, "metrics", d] = f"{fd.ROOT}/daily/metrics/{c}/{c}-metrics-{d:%Y-%m-%d}.zip"
    with cf.ThreadPoolExecutor(32) as ex:
        got = dict(zip(jobs, ex.map(lambda j: fd.get(jobs[j], raw / j[0] / j[1] / f"{j[2]:%Y-%m-%d}.zip"), jobs)))
    bad = [k for k, v in got.items() if v == "failed"]
    if bad:
        sys.exit(f"{len(bad)} downloads failed: {bad[:3]}")
    new = []
    for c in COINS:
        days = [d for (x, kind, d) in jobs if x == c and kind == "k5"]
        ok = [d for d in days if got[c, "k5", d] != "missing"]
        for d in days:
            aged = (end - d).days >= MAX_LAG
            if got[c, "k5", d] == "missing":
                if aged and ok and max(ok) > d:
                    continue                               # a hole that stays: later days exist
                break
            if got[c, "metrics", d] == "missing" and not aged:
                break
            x = day_bars(c, d, raw)
            if x is None:
                break
            new.append(x)
    b = pd.concat([x for x in (old, *new) if len(x)]).sort_values(["t", "coin"])[["coin", "t", "open", "high", "low", "close", "lsr"]]
    ends = b.groupby("coin").t.max().dt.normalize().reindex(COINS)
    late = [c for c in COINS if pd.isna(ends[c]) or (end - ends[c]).days >= MAX_LAG]
    if len(late) > len(COINS) // 3:
        sys.exit(f"archive is more than {MAX_LAG} days behind for {len(late)} coins: {late[:5]}")
    (out / "bars").mkdir(exist_ok=True)
    for m, x in b.groupby(b.t.dt.strftime("%Y-%m")):
        if new and m >= f"{min(y.t.min() for y in new):%Y-%m}":
            x.to_csv(out / "bars" / f"{m}.csv", index=False, lineterminator="\n")
    return b, ends, late


def rates(start, end, raw):
    """Settled funding from the monthly files; returns the rates and the moment up to which they are official."""
    months = pd.period_range(min(start, FIRST), end, freq="M")
    jobs = {(c, m): fd.ROOT + f"/monthly/fundingRate/{c}/{c}-fundingRate-{m}.zip" for c in COINS for m in months if m.end_time.normalize() <= end}
    with cf.ThreadPoolExecutor(32) as ex:
        got = dict(zip(jobs, ex.map(lambda j: fd.get(jobs[j], raw / j[0] / "funding" / f"{j[1]}.zip"), jobs)))
    if "failed" in got.values():
        sys.exit("funding downloads failed")
    res = {}
    for c in COINS:
        f, until = [], min(start, FIRST)
        for m in months:
            if got.get((c, m), "missing") == "missing":
                break
            f.append(table(raw / c / "funding" / f"{m}.zip"))
            until = (m + 1).start_time
        f = pd.concat(f) if f else pd.DataFrame(dict(calc_time=[], last_funding_rate=[]))
        s = pd.Series(f.last_funding_rate.to_numpy(float), pd.to_datetime(f.calc_time, unit="ms").dt.floor("min"))
        res[c] = (s[~s.index.duplicated()].sort_index(), until)
    return res


def coin_run(x, fr, first):
    """crypto.one for the single cell S6+O2 on 4-hour bars x (index = bar open)."""
    x = x.reindex(pd.date_range(x.index[0], x.index[-1], freq="4h"))
    x["close"] = x.close.ffill()
    for k in ("open", "high", "low"):
        x[k] = x[k].fillna(x.close)
    x["lsr"] = x.lsr.ffill(limit=6)
    for k in ("oi", "buy", "sell", "fund"):               # not used by this cell
        x[k] = 1.0
    cs = np.r_[0, np.cumsum(fr.to_numpy())]
    pay = cs[fr.index.searchsorted(x.index + H4, side="right")] - cs[fr.index.searchsorted(x.index, side="right")]
    size = (0.3 / (x.close.pct_change().rolling(180).std() * (365 * 6) ** 0.5)).clip(upper=1)
    g, ok, no = C.rules(x, "S6"), C.filters(x)["+O2"], pd.Series(False, x.index)
    r, expo, tr = E.sim(x, g["le"] & ok[0], no, g["lx"], no, 0.0007, size=size, fund=pay, first=int(x.index.searchsorted(first)))
    return x, r, expo, tr, size.shift() * (x.close.pct_change() - pay)


def crypto_cell(b, ends, late, funding, start):
    rows, net, hold = [], {}, {}
    alive = [c for c in COINS if c not in late]
    upto = min(ends[c] for c in alive)                    # the average needs every coin that still trades
    for c in COINS:
        if pd.isna(ends[c]):
            continue
        fr, until = funding[c]
        x, r, expo, tr, h = coin_run(b[b.coin == c].set_index("t").drop(columns="coin"), fr, FIRST)
        day = x.index.normalize()
        net[c], hold[c] = pd.Series(r, x.index).groupby(day).sum()[start:upto], h.groupby(day).sum()[start:upto]
        for n, (a, z, _, p, q) in enumerate(tr):
            live = expo[-1] > 0 and n == len(tr) - 1
            gone = live and c in late
            if live or x.index[z] >= start:
                closed = x.index[z] if not live else x.index[-1] + H4
                rows.append(dict(id=f"S6+O2|{c}|{x.index[a].strftime(FMT)}", cell="S6+O2", symbol=c, entry_utc=x.index[a].strftime(FMT), entry=x.open.iloc[a],
                                 size=q, status="ended" if gone else "open" if live else "closed", exit_utc="" if live and not gone else closed.strftime(FMT),
                                 exit=x.close.iloc[-1] if gone else np.nan if live else x.open.iloc[z], pct=p / q * 100,
                                 funding="final" if (closed < until and not live) else "provisional"))
    curve = pd.DataFrame({"S6+O2": pd.DataFrame(net).mean(axis=1), "S6+O2 hold": pd.DataFrame(hold).mean(axis=1)})
    return rows, curve, upto, min(f[1] for c, f in funding.items() if c in alive)


# ---------- log ----------
def merge(old, new, seen, now):
    """Entry facts and final results stay as logged; differences are returned."""
    fresh, rows, diffs = {r["id"]: r for r in new}, [], []
    note = lambda i, what, a, z: diffs.append(dict(found_at=now, id=i, what=what, logged=a, recomputed=z))
    far = lambda a, z, tol: not (pd.isna(a) and pd.isna(z)) and not abs(a - z) <= tol
    for r in old.to_dict("records"):
        n = fresh.pop(r["id"], None)
        if n is None:
            note(r["id"], "signal no longer found", r["entry_utc"], "")
        else:
            for k in ("entry", "size"):
                if far(r[k], n[k], 1e-5 * abs(r[k])):
                    note(r["id"], k, r[k], n[k])
            if r["status"] != "open" and r["exit_utc"] != n["exit_utc"]:
                note(r["id"], "exit", r["exit_utc"], n["exit_utc"])   # a logged exit stays
            elif r["status"] == "open" or r["funding"] != "final":
                r |= {k: n[k] for k in ("status", "exit_utc", "exit", "pct", "funding")}
            elif far(r["pct"], n["pct"], 0.01):
                note(r["id"], "result", f"{r['exit_utc']} {r['pct']:.3f}", f"{n['exit_utc']} {n['pct']:.3f}")
        rows.append(r)
    for r in fresh.values():
        if pd.Timestamp(r["entry_utc"]) < pd.Timestamp(seen.get(r["cell"], "1990-01-01")):
            note(r["id"], "signal appeared late", "", r["entry_utc"])
        rows.append(r | dict(logged_at=now))
    return pd.DataFrame(rows, columns=COLS).sort_values(["entry_utc", "id"]).reset_index(drop=True), diffs


def result(net, hold, per):
    net, hold = net.dropna(), hold.reindex(net.index).fillna(0)
    s = dict(days=len(net), total=float(net.sum() * 100), hold=float(hold.sum() * 100))
    if len(net) >= 60 and net.std() > 0:
        d = E.stats(net, hold, per)
        s |= dict(t=d["t"], alpha=d["alpha"], dd=d["dd"])
    return s


def verdict(net, hold, per, today):
    gone = [v for v in VERDICTS if v <= today]
    if not gone:
        return f"未到判定日（{VERDICTS[0].date()}）"
    s = result(net[net.index < gone[-1]], hold, per)
    if s["total"] <= 0:
        return "沒通過"
    return "通過" if s.get("t", 0) >= 2 and s["alpha"] > 0 else "證據不足"


def report(d, day, coin, plan, last, upto, until, late, diffs, start, today):
    f = lambda x, p="{:+.1f}%": "–" if x is None or pd.isna(x) else p.format(x)
    out = ["# YouTube 策略往後記錄", "", f"起算 {start.date()}。QQQ、SPY 資料到 **{last.date()}**，加密貨幣到 **{upto.date()}**，官方資金費率到 {(until - DAY).date()}。",
           "規則、記法與判定標準：main 分支的 `yt-stack/FORWARD.md`。這不是交易建議。", "",
           "## 下一個開盤", "", "依最後一根收完的日線。買賣都在下一個交易日開盤。", "", "| 規則 | 依據的收盤日 | 動作 |", "|---|---|---|", *plan, "",
           "## 成績（起算後每日淨報酬加總，含未平倉）", "", "| 規則 | 新的筆數 | 進行中 | 已結束 | 勝率 | 淨報酬 | 直接持有 | 永續版 | 最大回落 | t | 超額（年） | 判定 |", "|---" * 12 + "|"]
    for cell in LABEL:
        src, per = (coin, 365) if cell == "S6+O2" else (day, 252)
        n, h = src[cell], src[cell + " hold"]
        s = result(n, h, per)
        x = d[(d.cell == cell) & (pd.to_datetime(d.entry_utc, format="ISO8601") >= start)]
        z = x[x.status != "open"]
        perp = float(day[cell + " perp"].sum() * 100) if cell in DAILY else None
        out.append(f"| {LABEL[cell]} | {len(x)} | {(d[d.cell == cell].status == 'open').sum()} | {len(z)} | {f((z.pct > 0).mean() * 100 if len(z) else None, '{:.0f}%')} | "
                   f"{f(s['total'])} | {f(s['hold'])} | {f(perp)} | {f(s.get('dd'))} | {f(s.get('t'), '{:.2f}')} | {f(s.get('alpha'))} | {verdict(n, h, per, today)} |")
    out += ["", "t、回落和超額要滿 60 天才算。加密貨幣是各幣等權、按波動縮小部位後的平均。", "", "## 最近 40 筆", "",
            "| 進場 | 規則 | 標的 | 進場價 | 部位 | 狀態 | 結果 | 記錄時間 UTC |", "|---" * 8 + "|"]
    for r in d.iloc[::-1].head(40).itertuples():
        state = "進行中" if r.status == "open" else f"{r.exit_utc} {'停止交易' if r.status == 'ended' else '出場'}"
        tag = "（未實現）" if r.status == "open" else "（暫定）" if r.funding == "provisional" else ""
        mark = "（起算前）" if pd.Timestamp(r.entry_utc) < start else ""
        out.append(f"| {r.entry_utc}{mark} | {LABEL[r.cell]} | {r.symbol} | {r.entry:.6g} | {r.size * 100:.0f}% | {state} | {r.pct:+.2f}%{tag} | {r.logged_at} |")
    if d.empty:
        out.append("| 還沒有訊號 | | | | | | | |")
    if late:
        out += ["", f"存檔已停止更新的幣：{', '.join(late)}"]
    out += ["", f"重算出入：{diffs} 筆" + ("（見 `discrepancies.csv`）" if diffs else "") + "。"]
    return "\n".join(out) + "\n"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--start", default="2026-12-29")
    p.add_argument("--now", default="", help="replays only")
    p.add_argument("--raw", default=str(HERE / "data" / "forward_raw"))
    a = p.parse_args()
    if rules_hash() != RULES:
        sys.exit("a rule file has changed: the rules of the forward test are frozen")
    now = pd.Timestamp(a.now) if a.now else pd.Timestamp(dt.datetime.now(dt.timezone.utc).replace(tzinfo=None))
    out, start, end = pathlib.Path(a.out), pd.Timestamp(a.start), now.normalize() - DAY
    out.mkdir(parents=True, exist_ok=True)
    rows, day, plan, last = daily_cells(now, start)
    b, ends, late = crypto_bars(out, end, pathlib.Path(a.raw))
    more, coin, upto, until = crypto_cell(b, ends, late, rates(start, end, pathlib.Path(a.raw)), start)
    log, state, dif = out / "signals.csv", out / "state.json", out / "discrepancies.csv"
    old = pd.read_csv(log, keep_default_na=True) if log.exists() else pd.DataFrame(columns=COLS)
    old["exit_utc"] = old.exit_utc.astype(object).where(old.exit_utc.notna(), "")
    seen = json.loads(state.read_text())["seen"] if state.exists() else {}
    d, diffs = merge(old, rows + more, seen, now.strftime(FMT))
    known = pd.read_csv(dif) if dif.exists() else pd.DataFrame(columns=["found_at", "id", "what", "logged", "recomputed"])
    have = set(zip(known.id, known.what))
    diffs = [x for x in diffs if (x["id"], x["what"]) not in have]
    if diffs:
        known = pd.DataFrame(known.to_dict("records") + diffs)
        known.to_csv(dif, index=False, lineterminator="\n")
    d.to_csv(log, index=False, lineterminator="\n")
    day.join(coin, how="outer").rename_axis("day").round(8).to_csv(out / "daily.csv", lineterminator="\n")
    seen = {c: f"{last + DAY:%Y-%m-%d}" for c in DAILY} | {"S6+O2": f"{upto + DAY:%Y-%m-%d}"}
    state.write_text(json.dumps(dict(seen=seen, start=a.start, rules=RULES), indent=1) + "\n", encoding="utf-8")
    (out / "STATUS.md").write_text(report(d, day, coin, plan, last, upto, until, late, len(known), start, now.normalize()), encoding="utf-8", newline="\n")
    print("daily to", last.date(), "| crypto to", upto.date(), "| logged", len(d), "| new", len(d) - len(old), "| differences", len(diffs), "| stopped coins", late)


if __name__ == "__main__":
    main()
