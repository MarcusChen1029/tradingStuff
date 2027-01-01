"""Rule A9 before and after its publication (Quantpedia, 18 February 2022; second article 13 September 2023). Run: python flow-edges/published.py"""
import numpy as np

from a9 import COST, hold
from edges import tstat

B, E = hold("BTC", 1260, 1380), hold("ETH", 1260, 1380)
H = ((B - COST["BTC"] + E - COST["ETH"]) / 2).dropna()
for name, x, c in (("BTC", B, COST["BTC"]), ("ETH", E, COST["ETH"]), ("half each", H, 0)):
    for a, z, what in (("2020-01-01", "2022-02-18", "before the first article"), ("2022-02-19", "2026-10-31", "after the first article"), ("2023-09-14", "2026-10-31", "after the second article")):
        g, n = x[a:z], x[a:z] - c
        print(f"{name:9s} {what:25s} n {len(n):5d} after costs {n.mean() * 100:6.2f} bp t {tstat(n):5.2f}" + (f" | before costs {g.mean() * 100:6.2f} bp t {tstat(g):5.2f}" if c else ""))
for cost in (0, .02, .03, .04, .06, .08, .10):
    n = (B + E).dropna() / 2 - cost
    print(f"round trip cost {cost:.2f}%: {n.mean() * 365:6.1f}% a year (simple sum), t {tstat(n):.2f}; after the first article {n['2022-02-19':].mean() * 365:6.1f}%, t {tstat(n['2022-02-19':]):.2f}")
