"""Write the tables of REPORT.md (everything below the marker line) from data/summary.json."""
import json
from pathlib import Path

import sim
from summary import GROUPS

HERE = Path(__file__).parent
MARK = "<!-- tables by report.py -->"
NAMES = {"XAU": "黃金", "QQQ": "那斯達克 QQQ", "BTC": "BTC"}
KINDS = {"ALL": "全部", "NFP": "非農", "CPI": "CPI", "FOMC": "FOMC 利率決議", "PPI": "PPI", "GDP/PCE": "GDP／PCE", "Retail": "零售銷售", "JOLTS": "JOLTS",
         "Minutes": "FOMC 會議紀錄", "Other data": "其他數據", "Claims only": "只有初領失業金", "control": "對照：沒新聞的日子"}


def table(res, m, way, field):
    out = ["| 新聞 | 次數 | " + " | ".join(f"{n}RR" for n in sim.NS) + " |", "|---" * (len(sim.NS) + 2) + "|"]
    for g in GROUPS:
        c = [res[f"{m}|{way}|1|{g}|{n}"] for n in sim.NS]
        if c[0]["n"] >= 5:
            out.append(f"| {KINDS.get(g, g)} | {c[0]['n']} | " + " | ".join(f"{x[field][0]:+.2f} ± {x[field][1]:.2f}" for x in c) + " |")
    return "\n".join(out)


def main():
    res = json.loads((HERE / "data/summary.json").read_text())
    parts = []
    for way, name in (("a", "A 對沖（同時開多空）"), ("b", "B 突破掛單")):
        for m, market in NAMES.items():
            parts.append(f"### {name}：{market}\n\n扣掉 0.015% 來回成本和實測滑價：\n\n{table(res, m, way, 'measured')}\n\n完全不算成本：\n\n{table(res, m, way, 'gross')}\n")
    path = HERE / "REPORT.md"
    head = path.read_text(encoding="utf-8").split(MARK)[0]
    path.write_text(head + MARK + "\n\n" + "\n".join(parts), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
