"""Build data/events.json: one row per news time, {ts (ms, UTC), kinds, source}. See SPEC.md."""
import collections
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

DATA = Path(__file__).parent / "data"
NY = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")
SWITCH = date(2025, 4, 8)              # the labelled calendar ends on 2025-04-07
END = date(2026, 12, 22)

# Forex Factory event name -> (kind, usual New York time)
FF = {
    "Non-Farm Employment Change": ("NFP", "08:30"), "Unemployment Rate": ("NFP", "08:30"), "Average Hourly Earnings m/m": ("NFP", "08:30"),
    "CPI m/m": ("CPI", "08:30"), "CPI y/y": ("CPI", "08:30"), "Core CPI m/m": ("CPI", "08:30"),
    "PPI m/m": ("PPI", "08:30"), "Core PPI m/m": ("PPI", "08:30"),
    "Retail Sales m/m": ("Retail", "08:30"), "Core Retail Sales m/m": ("Retail", "08:30"),
    "Core PCE Price Index m/m": ("GDP/PCE", "08:30"), "Advance GDP q/q": ("GDP/PCE", "08:30"),
    "Prelim GDP q/q": ("GDP/PCE", "08:30"), "Final GDP q/q": ("GDP/PCE", "08:30"),
    "Employment Cost Index q/q": ("Other data", "08:30"), "Empire State Manufacturing Index": ("Other data", "08:30"),
    "Philly Fed Manufacturing Index": ("Other data", "08:30"),
    "ADP Non-Farm Employment Change": ("ADP", "08:15"),
    "ISM Manufacturing PMI": ("ISM", "10:00"), "ISM Services PMI": ("ISM", "10:00"), "JOLTS Job Openings": ("JOLTS", "10:00"),
    "CB Consumer Confidence": ("Other data", "10:00"), "Prelim UoM Consumer Sentiment": ("Other data", "10:00"),
    "Revised UoM Consumer Sentiment": ("Other data", "10:00"), "Pending Home Sales m/m": ("Other data", "10:00"),
    "Flash Manufacturing PMI": ("Other data", "09:45"), "Flash Services PMI": ("Other data", "09:45"),
    "FOMC Statement": ("FOMC", "14:00"), "Federal Funds Rate": ("FOMC", "14:00"), "FOMC Economic Projections": ("FOMC", "14:00"),
    "FOMC Meeting Minutes": ("Minutes", "14:00"),
    "Unemployment Claims": ("Claims", "08:30"),
}

# Official pages, read 2026-12-23: bls.gov/schedule/<year>/<month>_sched_list.htm and bea.gov/news/archive
BLS = {
    "NFP": "2025-05-02 2025-06-06 2025-07-03 2025-08-01 2025-09-05 2025-11-20 2025-12-16 2026-01-09 2026-02-11 2026-03-06 2026-04-03 "
           "2026-05-08 2026-06-05 2026-07-02 2026-08-07 2026-09-04 2026-10-02 2026-11-06 2026-12-04",
    "CPI": "2025-04-10 2025-05-13 2025-06-11 2025-07-15 2025-08-12 2025-09-11 2025-10-24 2025-12-18 2026-01-13 2026-02-13 2026-03-11 "
           "2026-04-10 2026-05-12 2026-06-10 2026-07-14 2026-08-12 2026-09-11 2026-10-14 2026-11-10 2026-12-10",
    "PPI": "2025-04-11 2025-05-15 2025-06-12 2025-07-16 2025-08-14 2025-09-10 2025-11-25 2026-01-14 2026-01-30 2026-02-27 2026-03-18 "
           "2026-04-14 2026-05-13 2026-06-11 2026-07-15 2026-08-13 2026-09-10 2026-10-15 2026-11-13 2026-12-15",
    "Other data": "2025-04-30 2025-07-31 2025-12-10 2026-02-10 2026-04-30 2026-07-31 2026-10-30",          # employment cost index
    "GDP/PCE": "2025-04-30 2025-05-30 2025-06-26 2025-06-27 2025-07-31 2025-08-29 2025-09-25 2025-09-26 2025-12-23",
}
SURPRISE = {date(2020, 3, 3), date(2020, 3, 15), date(2020, 3, 16)}             # emergency rate cuts: nobody could place orders before them
JOLTS = ("2025-04-29 2025-06-03 2025-07-01 2025-07-29 2025-09-03 2025-09-30 2025-12-09 2026-01-07 2026-02-05 2026-03-13 2026-03-31 "
         "2026-05-05 2026-06-02 2026-06-30 2026-08-04 2026-09-01 2026-09-29 2026-11-03 2026-12-01")
HOLIDAYS = {date.fromisoformat(d) for d in (
    "2025-05-26 2025-06-19 2025-07-04 2025-09-01 2025-10-13 2025-11-11 2025-11-27 2025-12-25 2026-01-01 2026-01-19 2026-02-16 2026-05-25 "
    "2026-06-19 2026-07-03 2026-09-07 2026-10-12 2026-11-11 2026-11-26 2026-12-25").split()}


def at(day, clock):
    h, m = map(int, clock.split(":"))
    return int(datetime(day.year, day.month, day.day, h, m, tzinfo=NY).timestamp() * 1000)


def labelled():
    """The Forex Factory copy: keep its date, take the clock time from the table above (see SPEC.md)."""
    out, check, other = [], collections.Counter(), collections.Counter()
    for r in json.loads((DATA / "ff_usd_high.json").read_text(encoding="utf-8")):
        day = date.fromisoformat(r["DateTime"][:10])
        clock = r["DateTime"][11:16]
        if r["Event"] in FF:
            kind, usual = FF[r["Event"]]
            ts = at(day, usual)
            if clock != "00:00":       # Tehran wall clock; the written offset is wrong after 2022 (no summer time there since then)
                tehran = datetime.fromtimestamp(ts / 1000, ZoneInfo("Asia/Tehran"))
                check[(kind, tehran.strftime("%H:%M") == clock)] += 1
                if tehran.strftime("%H:%M") != clock:
                    other[(r["Event"], r["DateTime"], tehran.strftime("%H:%M"))] += 1
                    real = datetime.fromisoformat(r["DateTime"][:19]).replace(tzinfo=ZoneInfo("Asia/Tehran"))
                    real = int(real.timestamp() * 1000)
                    # a few minutes late = when the row was posted, one hour off = a summer-time slip; else a real change of time
                    if abs(real - ts) > 5 * 60_000 and abs(real - ts) != 3600_000:
                        ts = real
            if day not in SURPRISE:
                out.append((ts, kind))
        elif "Speaks" in r["Event"] or "Testifies" in r["Event"] or r["Event"] == "FOMC Press Conference":
            if clock != "00:00":
                real = datetime.fromisoformat(r["DateTime"][:19]).replace(tzinfo=ZoneInfo("Asia/Tehran"))
                out.append((int(real.timestamp() * 1000), "Speech"))
    return out, check, other


def official():
    out = [(at(date.fromisoformat(d), "08:30"), k) for k, days in BLS.items() for d in days.split()]
    out += [(at(date.fromisoformat(d), "10:00"), "JOLTS") for d in JOLTS.split()]
    out.append((at(date(2025, 12, 5), "10:00"), "GDP/PCE"))              # the September report, late because of the shutdown
    names = {"FOMC Rate Decision": "FOMC", "FOMC Minutes": "Minutes", "Retail Sales (Advance)": "Retail", "Personal Income and Outlays (PCE)": "GDP/PCE"}
    for r in json.loads((DATA / "us_official.json").read_text(encoding="utf-8")):
        ts = int(datetime.fromisoformat(r["scheduled_at"].replace("Z", "+00:00")).timestamp() * 1000)
        kind = names.get(r["event_name"]) or ("GDP/PCE" if r["event_name"].startswith("GDP (") or r["event_name"].startswith("Gross") else None)
        if kind:
            out.append((ts, kind))
    day = date(2025, 4, 1)
    while day <= END:                                                     # ISM: business day 1 and 3 of the month; claims: every Thursday
        first = day.replace(day=1)
        n = sum(1 for i in range((day - first).days + 1)
                if (d := first + timedelta(i)).weekday() < 5 and d not in HOLIDAYS)
        work = day.weekday() < 5 and day not in HOLIDAYS
        if work and n in (1, 3) and first != date(2026, 1, 1) and day != date(2026, 4, 3):   # Good Friday: the date is not certain
            out.append((at(day, "10:00"), "ISM"))
        closed = date(2025, 10, 1) <= day <= date(2025, 11, 13)           # shutdown: no claims report
        if not closed and ((day.weekday() == 3 and work) or (day.weekday() == 2 and work and day + timedelta(1) in HOLIDAYS)):
            out.append((at(day, "08:30"), "Claims"))
        day += timedelta(1)
    out += [(at(date(2026, 1, 5), "10:00"), "ISM"), (at(date(2026, 1, 7), "10:00"), "ISM")]
    return out


def build():
    ff, check, other = labelled()
    lo, cut, hi = at(date(2020, 1, 1), "00:00"), at(SWITCH, "00:00"), at(END, "23:59")
    merged = collections.defaultdict(set)
    for ts, k in ff:
        if lo <= ts < cut:
            merged[ts].add(k)
    for ts, k in official():
        if cut <= ts <= hi:
            merged[ts].add(k)
    rows = [{"ts": ts, "kinds": sorted(k), "source": "ff" if ts < cut else "official"} for ts, k in sorted(merged.items())]
    return rows, check, other


if __name__ == "__main__":
    rows, check, other = build()
    (DATA / "events.json").write_text(json.dumps(rows), encoding="utf-8")
    print(len(rows), "news times")
    print("clock check (kind, agrees):", dict(check))
    print("other clock:", list(other)[:40], len(other))
    per = collections.Counter((k, r["source"]) for r in rows for k in r["kinds"])
    print(per)
