"""Family M of SPEC.md: ridge and boosted trees, fitted on the search years, read on the check years. Run: python scalp/models.py <market>"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
import scalp as S
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler


def features(k):
    f = [np.clip(np.nan_to_num(k.f[x]), -8, 8) for x in ("z1", "z5", "z15", "z60", "str", "brk30", "brk60", "brk240", "rv", "w30")]
    if k.m in S.CRYPTO:
        f += [np.clip(k.f[x], -6, 6) for x in ("of5", "of15")]
    f += [np.log(k.s), np.log(k.s / k.s1d), np.sin(k.hm * np.pi / 720), np.cos(k.hm * np.pi / 720), k.wd]
    return np.column_stack(f).astype(np.float32)


def main(m, upto=None):
    k = S.Market(m, upto or S.P[m][2])
    X, (a, b, e) = features(k), S.splits(m, k.t)
    for h in S.HOLD:
        ok = (k.ex[h] > 0) & (k.sess >= 0)
        i = np.arange(len(k.t))
        y = np.zeros(len(k.t)); y[ok] = k.ret(i[ok], h, 1.)
        unit = 100 * k.s * h ** .5                                  # learn the move in volatility units, trade it in %
        tr = np.flatnonzero(a & ok)[::3]
        yt = np.clip(y[tr] / unit[tr], -5, 5)
        sc = StandardScaler().fit(X[tr])
        for name, mod, Z in (("ridge", Ridge(1000.), sc.transform(X)), ("trees", HistGradientBoostingRegressor(max_iter=150, learning_rate=.05, max_leaf_nodes=16, min_samples_leaf=2000, l2_regularization=100., random_state=0), X)):
            mod.fit(Z[tr], yt)
            p = mod.predict(Z) * unit
            for mult in (1, 2):
                sig = np.where(np.abs(p) > mult * S.COST[m], np.sign(p), 0.)
                for sn in ["All day"] + S.SESS:
                    j = S.pick(sig, k.ex[h], ok if sn == "All day" else k.sess == S.SESS.index(sn))
                    out = []
                    for q in ((a, b) if upto is None else (a, b, e)):
                        w = j[q[j]]
                        out.append(S.tstat(k.ret(w, h, sig[w]) - S.COST[m], k.day[w]))
                    print(f"{m:6s} {name} {h:2d}m x{mult} {sn:8s} " + " | ".join(f"n {x['n']:6d} net {x['mean']:+.4f} t {x['t']:+5.1f}" for x in out)
                          + f" | corr check {np.corrcoef(p[b & ok], y[b & ok])[0, 1]:+.3f}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
