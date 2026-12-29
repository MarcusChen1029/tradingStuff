"""Earnings times of 8 stocks: acceptance time (UTC) of 8-K filings with item 2.02 on SEC EDGAR, read 2026-12-29 -> data/earnings.json"""
import json
from datetime import datetime
import fetch as F
A = """NVDA 2026-11-17T21:20:51 2026-08-26T20:21:19 2026-05-20T20:21:19
TSLA 2026-10-21T20:41:42 2026-10-02T13:04:26 2026-07-22T20:35:52 2026-07-02T13:01:26 2026-04-22T20:10:44 2026-04-02T13:07:13
AAPL 2026-11-02T21:30:23 2026-07-30T20:30:28 2026-04-30T20:30:41
MU 2026-12-17T21:02:00 2026-09-30T20:02:22 2026-06-24T20:02:01 2026-03-18T20:02:14
META 2026-10-21T20:03:35 2026-07-29T20:03:23 2026-04-29T20:05:41
GOOGL 2026-10-28T20:01:33 2026-07-22T20:01:36 2026-04-29T20:01:35
AMD 2026-11-03T21:16:27 2026-08-04T20:16:24 2026-05-05T20:16:06
COIN 2026-10-29T20:09:03 2026-07-30T20:06:18 2026-05-07T20:11:02"""
out = []
for line in A.splitlines():
    s, *ts = line.split()
    for a in ts:
        t = datetime.fromisoformat(a + "+00:00").astimezone(F.NY)
        out.append(dict(sym=s, accepted=t.isoformat(), t=F.ms(t.date(), 16, 0) if t.hour >= 16 else int(t.timestamp()) // 60 * F.MIN - 60 * F.MIN))
(F.DATA / "earnings.json").write_text(json.dumps(out)); print(len(out))
