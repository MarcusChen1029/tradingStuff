"""Whole-history backtest of the five rules, compounded, up to the last finished day. Writes BACKTEST.md. No rule is changed."""
import concurrent.futures as cf, pathlib, sys
import numpy as np, pandas as pd
import crypto as C, daily as D
HERE = pathlib.Path(__file__).parent
sys.stdout.reconfigure(encoding="utf-8")
RULES = [("QQQ 急跌反彈", "D3 QQQ"), ("SPY 急跌反彈（SMA200 之上）", "D3+F SPY"), ("SPY 週一收低", "D4 SPY"), ("SPY SMA225 趨勢", "T1 SPY")]

def curve(r):
    e = (1 + r).cumprod()
    y = (r.index[-1] - r.index[0]).days / 365.25
    return dict(end=10000 * e.iloc[-1], cagr=(e.iloc[-1] ** (1 / y) - 1) * 100, dd=(e / e.cummax().clip(lower=1) - 1).min() * 100)

def trades(p):
    p = np.asarray(p) * 100
    w, l = p[p > 0], p[p <= 0]
    return dict(n=len(p), win=len(w) / len(p) * 100, aw=w.mean() if len(w) else 0, al=l.mean() if len(l) else 0, avg=p.mean(), pf=w.sum() / -l.sum() if len(l) else np.inf, worst=p.min())

def row(name, r, p, h=None):
    a, t = curve(r), trades(p)
    s = f"| {name} | {r.index[0]:%Y-%m} | {t['n']} | {t['win']:.0f}% | {t['aw']:+.2f}% | {t['al']:+.2f}% | {t['avg']:+.2f}% | {t['pf']:.2f} | {t['worst']:+.1f}% | {a['cagr']:+.1f}% | {a['dd']:.1f}% | ${a['end']:,.0f} |"
    if h is not None:
        b = curve(h); s += f" {b['cagr']:+.1f}% | {b['dd']:.1f}% | ${b['end']:,.0f} |"
    return s

HEAD = "| 規則 | 開始 | 筆數 | 勝率 | 平均賺 | 平均賠 | 每筆平均 | 獲利因子 | 最差一筆 | 年化 | 最大回落 | 1 萬變成 |"
HOLD = " 持有年化 | 持有回落 | 持有 1 萬變成 |"
bar = lambda h: "|" + "---|" * (h.count("|") - 1)

if __name__ == "__main__":
    out, base, perp = [], D.run(), D.run(True)
    last = base["D3 QQQ"][0].index[-1]
    for title, a in (("全部歷史", "1990-01-01"), ("2016 年之後", "2016-01-01"), ("最近 3 年", last - pd.DateOffset(years=3)), ("最近 1 年", last - pd.DateOffset(years=1))):
        a = pd.Timestamp(a)
        out += [f"\n## QQQ、SPY：{title}（到 {last:%Y-%m-%d}）\n", HEAD + HOLD, bar(HEAD + HOLD)]
        for nm, k in RULES:
            r, h, t = base[k]
            out.append(row(nm, r[a:], [x[3] for x in t if x[0] >= a], h[a:]))
    H = "| 規則 | 年化 | 最大回落 | 1 萬變成 |"
    out += ["\n## 改用永續合約（2016 年之後，每邊 0.07%、多單每天 0.03% 費率，假設值）\n", H, bar(H)]
    for nm, k in RULES:
        c = curve(perp[k][0]["2016-01-01":]); out.append(f"| {nm} | {c['cagr']:+.1f}% | {c['dd']:.1f}% | ${c['end']:,.0f} |")
    with cf.ProcessPoolExecutor(6) as ex:
        res = {c: (o["S6+O2"], t["S6+O2"]) for c, o, t, _ in ex.map(C.one, C.OLD + C.NEW)}
    y = lambda r: ((1 + r).groupby(r.index.year).prod() - 1) * 100
    port = {}
    out += ["\n## 加密貨幣：均線交叉＋散戶在對面（4 小時）\n", HEAD, bar(HEAD)]
    for nm, cs in (("20 個考題幣", C.NEW), ("原本 6 幣", C.OLD), ("26 幣全部", C.OLD + C.NEW)):
        r = pd.DataFrame({c: res[c][0] for c in cs}).mean(axis=1).dropna()
        port[nm] = r
        out.append(row(nm, r, [x[2] for c in cs for x in res[c][1]]))
        a = pd.Timestamp("2025-12-26")
        out.append(row(nm + "，最近 1 年", r[a:], [x[2] for c in cs for x in res[c][1] if x[0] >= a]))
    years = pd.DataFrame({**{nm: y(base[k][0]) for nm, k in RULES}, "QQQ 持有": y(base["D3 QQQ"][1]), "SPY 持有": y(base["D4 SPY"][1]), "加密 20 幣": y(port["20 個考題幣"])})
    H = "| 年 | " + " | ".join(years) + " |"
    out += ["\n## 每一年\n", H, bar(H)] + [f"| {i} | " + " | ".join("–" if np.isnan(v) else f"{v:+.1f}%" for v in x) + " |" for i, x in zip(years.index, years.to_numpy())]
    H = "| 幣 | 筆數 | 勝率 | 每筆平均 | 獲利因子 | 年化 | 最大回落 | 1 萬變成 | 資料到 |"
    out += ["\n## 加密貨幣逐幣（按波動縮小部位）\n", H, bar(H)]
    for c in sorted(res, key=lambda c: -curve(res[c][0].dropna())["end"]):
        r, t = res[c][0].dropna(), trades([x[2] for x in res[c][1]]); a = curve(r)
        out.append(f"| {c[:-4]} | {t['n']} | {t['win']:.0f}% | {t['avg']:+.2f}% | {t['pf']:.2f} | {a['cagr']:+.1f}% | {a['dd']:.1f}% | ${a['end']:,.0f} | {r.index[-1]:%Y-%m-%d} |")
    # check: compounding the daily returns must equal compounding the trades
    for nm, k in RULES:
        r, _, t = base[k]
        print(nm, "days in market %.0f%%" % ((r != 0).mean() * 100), "sum of trades %.2f%% vs sum of days %.2f%%" % (sum(x[3] for x in t) * 100, r.sum() * 100))
    top = "# 5 條規則的完整回測\n\n規則沒有改。訊號看收盤，下一根開盤成交，已扣成本（ETF 每邊 0.02%，加密貨幣每邊 0.07% 加實際資金費率）。這裡是複利，和 `REPORT.md` 的單利數字不同。\n這些規則是從 137 格裡挑出來的，所以歷史成績會偏好看；QQQ／SPY 在 2016 年以前、原本 6 幣是挑選時用過的資料。\n"
    (HERE / "BACKTEST.md").write_text(top + "\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(out))
