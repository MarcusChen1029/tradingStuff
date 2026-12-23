"""Write the tables of REPORT-FX.md (everything below the marker line) from data/ticks_summary.json."""
import json
from pathlib import Path

import sim
import ticks
from report import KINDS, MARK
from ticks_summary import GROUPS

HERE = Path(__file__).resolve().parent
NAMES = {"EURUSD": "EURUSD", "XAUUSD": "黃金 XAUUSD"}
WAYS = {"a": "A 對沖（同時開多空）", "b": "B 突破掛單"}
FILLS = {"real": "真實：慢 250 毫秒、加手續費（判斷用這個）", "spread": "點差：沒有延遲、沒有手續費", "best": "最樂觀：停利跳空也給更好的價格", "gross": "毛利：不算任何成本"}
HEAD = " | ".join(f"{n}RR" for n in sim.NS) + " |"


def show(c):
    return f"{c['mean']:+.2f} ± {c['se']:.2f}"


def main():
    res = json.loads((HERE / "data/ticks_summary.json").read_text())
    parts = []
    for way, name in WAYS.items():
        for pair, market in NAMES.items():
            get = lambda k, g, mode: [res[f"{pair}|{way}|{k:g}|{g}|{n}|{mode}"] for n in sim.NS]
            parts.append(f"### {name}：{market}\n\n全部新聞（{get(1, 'ALL', 'real')[0]['n']} 次），停損 1 倍 ATR，每種成交方式：\n")
            parts.append("| 成交方式 | " + HEAD + "\n" + "|---" * 9 + "|\n" + "\n".join(f"| {t} | " + " | ".join(map(show, get(1, "ALL", m))) + " |" for m, t in FILLS.items()) + "\n")
            parts.append("「真實」成交，每種停損大小：\n\n| 停損 | " + HEAD + "\n" + "|---" * 9 + "|\n" + "\n".join(f"| {k:g} 倍 ATR | " + " | ".join(map(show, get(k, "ALL", "real"))) + " |" for k in ticks.SIZES) + "\n")
            rows = [(g, get(1, g, "real")) for g in GROUPS]
            parts.append("「真實」成交，停損 1 倍 ATR，每種新聞：\n\n| 新聞 | 次數 | " + HEAD + "\n" + "|---" * 10 + "|\n"
                         + "\n".join(f"| {KINDS.get(g, g)} | {c[0]['n']} | " + " | ".join(map(show, c)) + " |" for g, c in rows if c[0]["n"] >= 5) + "\n")
    path = HERE / "REPORT-FX.md"
    head = path.read_text(encoding="utf-8").split(MARK)[0] if path.exists() else ""
    path.write_text(head + MARK + "\n\n" + "\n".join(parts), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
