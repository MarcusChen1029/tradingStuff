"""Spread and cost of a market order from a recording. python book_read.py <file.jsonl.gz>"""
import datetime as dt, gzip, json, sys, numpy as np, pandas as pd
NY = "America/New_York"; SIZES = (1000, 5000, 25000)
def walk(levels, usd):
    left, got = usd, 0.
    for p, q in levels:
        p, q = float(p), float(q); v = min(left, p * q); got += v / p; left -= v
        if left <= 1e-6: return usd / got
    return np.nan
def main(path):
    R = []
    for line in gzip.open(path, "rt"):
        t, s, b, a, _ = json.loads(line); B, A = float(b[0][0]), float(a[0][0]); m = (A + B) / 2
        R.append((t, s, m, (A - B) / m * 100, *[((walk(a, u) / m - 1) + (1 - walk(b, u) / m)) / 2 * 100 for u in SIZES]))
    T = pd.DataFrame(R, columns=["t", "sym", "mid", "spread", *[f"c{u}" for u in SIZES]]); T["ny"] = pd.to_datetime(T.t, unit="s", utc=True).dt.tz_convert(NY); print(T.ny.min(), T.ny.max(), "messages", len(T))
    # one value per second and symbol (last book), so busy seconds do not count more
    T["sec"] = T.t.astype(int); S = T.groupby(["sym", "sec"]).last().groupby("sym", group_keys=True).apply(lambda g: g.droplevel(0).reindex(range(g.index[0][1], g.index[-1][1] + 1)).ffill(), include_groups=False).reset_index()
    S.columns = ["sym", "sec", *S.columns[2:]]; S["hm"] = pd.to_datetime(S.sec, unit="s", utc=True).dt.tz_convert(NY).dt.strftime("%H:%M")
    def part(h):
        return "1 before 9:29" if h < "09:29" else "2 9:29" if h == "09:29" else "3 9:30" if h == "09:30" else "4 9:31-34" if h < "09:35" else "5 9:35-44" if h < "09:45" else "6 later"
    S["part"] = S.hm.map(part)
    print("spread in % (median / 90%), then one-way cost against mid in % for", SIZES, "USD (mean; empty = book too thin)")
    print(S.groupby(["sym", "part"]).agg(sec=("sec", "size"), spread=("spread", "median"), spread90=("spread", lambda x: x.quantile(.9)), **{f"c{u}": (f"c{u}", "mean") for u in SIZES}, thin25=(f"c{SIZES[-1]}", lambda x: x.isna().mean())).round(4).to_string())
if __name__ == "__main__": main(sys.argv[1])
