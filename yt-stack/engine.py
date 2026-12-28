"""Shared pieces: indicators, a bar-by-bar simulator (signal at the close, fill at the next open), scores."""
import numpy as np
import pandas as pd


def sma(x, n): return x.rolling(n).mean()
def ema(x, n): return x.ewm(span=n, adjust=False, min_periods=n).mean()
def rma(x, n): return x.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
def zs(x, n):
    r = x.rolling(n, min_periods=n)
    return (x - r.mean()) / r.std(ddof=0).replace(0, np.nan)
def wma(x, n):
    w = np.arange(1, n + 1) / (n * (n + 1) / 2)
    return pd.Series(np.convolve(x.to_numpy(float), w[::-1], "full")[: len(x)], x.index).where(np.arange(len(x)) >= n - 1)
def hma(x, n): return wma((2 * wma(x, n // 2) - wma(x, n)).fillna(0), int(round(n ** 0.5))).where(np.arange(len(x)) >= 2 * n)
def tr(b):
    p = b.close.shift()
    return pd.concat([b.high - b.low, (b.high - p).abs(), (b.low - p).abs()], axis=1).max(axis=1)
def rsi(c, n):
    d = c.diff()
    u, v = rma(d.clip(lower=0), n), rma((-d).clip(lower=0), n)
    return 100 - 100 / (1 + u / v.replace(0, 1e-12))
def adx(b, n):
    up, dn = b.high.diff(), -b.low.diff()
    a = rma(tr(b), n)
    p = 100 * rma(up.where((up > dn) & (up > 0), 0), n) / a
    m = 100 * rma(dn.where((dn > up) & (dn > 0), 0), n) / a
    return rma((100 * (p - m).abs() / (p + m)).fillna(0), n)
def chop(b, n): return 100 * np.log10(tr(b).rolling(n).sum() / (b.high.rolling(n).max() - b.low.rolling(n).min())) / np.log10(n)
def linreg(c, n):
    """End value of the least-squares line through the last n closes = 3 WMA - 2 SMA."""
    return 3 * wma(c, n) - 2 * sma(c, n)
def swma(x): return (x + 2 * x.shift() + 2 * x.shift(2) + x.shift(3)) / 6
def cross(a, b): return (a > b) & (a.shift() <= b.shift())
def supertrend(b, n, k):
    a, mid = (rma(tr(b), n) * k).to_numpy(), ((b.high + b.low) / 2).to_numpy()
    c, up, dn, d = b.close.to_numpy(), mid + a, mid - a, np.zeros(len(b))
    for i in range(1, len(b)):
        if np.isnan(a[i]):
            continue
        if not np.isnan(up[i - 1]):
            up[i] = up[i] if up[i] < up[i - 1] or c[i - 1] > up[i - 1] else up[i - 1]
            dn[i] = dn[i] if dn[i] > dn[i - 1] or c[i - 1] < dn[i - 1] else dn[i - 1]
        d[i] = 1 if c[i] > up[i - 1] else -1 if c[i] < dn[i - 1] else d[i - 1]
    return pd.Series(d, b.index)


def sim(b, le, se, lx, sx, cost, size=None, pct=None, stop=None, trail=None, atr=None, bars=None, fund=None, first=0):
    """Position state machine. Entries/exits are booleans at the close. A position closes on its exit signal, an
    opposite entry, the stop (touched inside the bar) or after `bars` bars. Returns per-bar net return and trades."""
    o, h, l, c = (b[x].to_numpy(float) for x in ("open", "high", "low", "close"))
    f = lambda s: np.zeros(len(b), bool) if s is None else s.fillna(False).to_numpy(bool)
    le, se, lx, sx = f(le), f(se), f(lx), f(sx)
    a = None if atr is None else atr.to_numpy(float)
    w = np.ones(len(b)) if size is None else np.nan_to_num(size.to_numpy(float))
    fd = np.zeros(len(b)) if fund is None else fund
    n, ret, expo, out = len(b), np.zeros(len(b)), np.zeros(len(b)), []
    side, q, entry, st, best, since, acc = 0, 0.0, 0.0, None, 0.0, 0, 0.0
    for i in range(max(first, 1), n):
        s = i - 1
        r = 0.0
        if side:
            quit_ = (lx[s] or se[s]) if side > 0 else (sx[s] or le[s])
            if quit_ or (bars and i - since >= bars):
                x = side * q * (o[i] / c[s] - 1) - q * cost
                r += x
                out.append((since, i, side, acc + x, q))
                side = 0
        started = False
        if not side and (le[s] or se[s]) and not (le[s] and se[s]) and w[s] > 0 and (a is None or a[s] > 0):
            side, q, entry, since, best, acc = (1 if le[s] else -1), w[s], o[i], i, o[i], 0.0
            st = entry * (1 - side * pct) if pct else entry - side * stop * a[s] if stop else entry - side * trail * a[s] if trail else None
            r -= q * cost
            acc -= q * cost
            started = True
        if side:
            ref = o[i] if started else c[s]
            hit = st is not None and (l[i] <= st if side > 0 else h[i] >= st)
            if hit:
                px = min(st, o[i]) if side > 0 else max(st, o[i])
                x = side * q * (px / ref - 1) - q * cost
                r += x
                out.append((since, i, side, acc + x, q))
                expo[i] = side * q
                side = 0
            else:
                x = side * q * (c[i] / ref - 1) - side * q * fd[i]
                r += x
                acc += x
                expo[i] = side * q
                if trail:
                    best = max(best, h[i]) if side > 0 else min(best, l[i])
                    if a[i] > 0:
                        new = best - side * trail * a[i]
                        st = max(st, new) if side > 0 else min(st, new)
        ret[i] = r
    if side:
        out.append((since, n - 1, side, acc, q))
    return ret, expo, out


def stats(r, m=None, per=365):
    """Daily net returns -> yearly return, Sharpe, t, max drawdown; alpha against the benchmark series m."""
    r = r.dropna()
    if len(r) < 60 or r.std() == 0:
        return dict(days=len(r))
    sh = r.mean() / r.std() * per ** 0.5
    e = (1 + r).cumprod()
    d = dict(days=len(r), ret=r.mean() * per * 100, vol=r.std() * per ** 0.5 * 100, sharpe=sh, t=sh * (len(r) / per) ** 0.5,
             dd=float((e / e.cummax().clip(lower=1) - 1).min() * 100), total=float((e.iloc[-1] - 1) * 100))
    if m is not None:
        x = m.reindex(r.index).fillna(0)
        beta = r.cov(x) / x.var()
        res = r - beta * x
        d |= dict(beta=beta, alpha=res.mean() * per * 100, alpha_t=res.mean() / res.std() * len(r) ** 0.5)
    return {k: float(v) if k != "days" else v for k, v in d.items()}
