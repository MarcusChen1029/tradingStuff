"""After the exam, description only: the nearest miss (limit fade, half way back, 30 minutes) in every session and period. Run: python scalp/sessions.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import scalp as S
from makers import run

for m in ("BTC", "ETH", "SOL"):
    K = S.Market(m, S.P[m][3])
    for k in (4., 5., 6.):
        for sn in ["All day"] + S.SESS:
            e, _, net, _ = run(K.o, K.h, K.l, K.c, K.t, K.s, K.sess >= 0 if sn == "All day" else K.sess == S.SESS.index(sn), k, .5, 30, False, S.COST[m] / 2)
            x = [S.tstat(net[w], K.day[e][w]) for w in S.splits(m, K.t[e])]
            print(f"{m} k{k:.0f} {sn:8s} " + " | ".join(f"n {q['n']:5d} {q['mean']:+.3f}% t {q['t']:+.1f} win {100 * q['win']:.0f}%" for q in x) + f" | worst {net.min():+.1f}%", flush=True)
