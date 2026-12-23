"""Get the news times: two public calendars, read through the Hugging Face JSON API (no key).

data/ff_usd_high.json   Ehsanrs2/Forex_Factory_Calendar, USD rows with "High Impact Expected", 2020 to 2025-04-07
data/us_official.json   XOOMAR/us-economic-release-calendar, official US release times, 2021 to today
"""
import json
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATA = Path(__file__).parent / "data"
API = "https://datasets-server.huggingface.co"


def get(url):
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=40) as r:
                return json.load(r)
        except (OSError, ValueError):
            time.sleep(1 + 2 * attempt)
    raise RuntimeError(url)


def pages(path, **q):
    """All rows behind one endpoint, 100 at a time, four requests at once."""
    def one(offset):
        return get(f"{API}/{path}?" + urllib.parse.urlencode({**q, "config": "default", "split": "train", "offset": offset, "length": 100}))
    first = one(0)
    total = first["num_rows_total"]
    with ThreadPoolExecutor(4) as pool:
        rest = list(pool.map(one, range(100, total, 100)))
    rows = [r["row"] for p in [first, *rest] for r in p["rows"]]
    assert len(rows) == total, (len(rows), total)
    return rows


def main():
    DATA.mkdir(exist_ok=True)
    ff = pages("filter", dataset="Ehsanrs2/Forex_Factory_Calendar",
               where="\"Currency\"='USD' AND \"Impact\"='High Impact Expected' AND \"DateTime\">='2020'")
    for r in ff:
        r.pop("Detail", None)
    us = pages("rows", dataset="XOOMAR/us-economic-release-calendar")
    for name, rows in (("ff_usd_high", ff), ("us_official", us)):
        (DATA / f"{name}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")
        print(name, len(rows))


if __name__ == "__main__":
    main()
