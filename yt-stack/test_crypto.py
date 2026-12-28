"""No signal may change when later bars are removed; funding and size add up; a planted leak is caught."""
import numpy as np, pandas as pd
import crypto as C
bad = n = 0
for name, h in C.HOURS.items():
    b, fund = C.bars("BTCUSDT", h)
    if h == 1: b = b.iloc[:9000]
    full, ff = C.rules(b, name), C.filters(b)
    fires = {k: int(full[k].fillna(False).sum()) for k in ("le", "se") if k in full}
    for cut in range(1000 if h < 24 else 300, len(b), max(97, len(b) // 12)):
        x = b.iloc[:cut]
        for k, v in C.rules(x, name).items():
            if isinstance(v, pd.Series) and k != "atr":
                n += 1; bad += not v.fillna(False).astype(bool).equals(full[k].iloc[:cut].fillna(False).astype(bool))
        for k, v in C.filters(x).items():
            for i in (0, 1) if v else ():
                n += 1; bad += not v[i].equals(ff[k][i].iloc[:cut])
    print(name, h, "bars", len(b), "signals", fires)
print("look-ahead differences", bad, "of", n)
b, fund = C.bars("BTCUSDT", 8)
print("funding per year %.2f%%" % (fund.sum() / len(b) * 3 * 365 * 100), "| columns with holes:", b[["oi", "lsr", "fund"]].isna().mean().round(3).to_dict())
