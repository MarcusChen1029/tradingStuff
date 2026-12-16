"""Keep web/stats.js current: after every 15-minute candle, fetch it and rebuild the tables.

start.bat runs this next to the page. Close its window to stop.
"""
import contextlib
import io
import socket
import sys
import time

import analyze
import fetch

STEP = 15 * 60


def cycle():
    t0 = time.time()
    with contextlib.redirect_stdout(io.StringIO()):
        failed = fetch.refresh()
    t1 = time.time()
    res = analyze.run()
    end = time.strftime("%m/%d %H:%M", time.localtime(res["end"] / 1000))
    print(f"{time.strftime('%H:%M:%S')}  statistics up to {end}  (download {t1 - t0:.0f}s, tables {time.time() - t1:.0f}s)"
          + (f"  not updated: {', '.join(failed)}" if failed else ""), flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    lock = socket.socket()                     # only one updater at a time
    try:
        lock.bind(("127.0.0.1", 51815))
    except OSError:
        sys.exit("The updater is already running.")
    print("Updating after every 15-minute candle. Close this window to stop.", flush=True)
    while True:
        due = (time.time() // STEP + 1) * STEP + 3
        try:
            cycle()
        except Exception as e:                 # no network, for example: try again in a minute
            print(time.strftime("%H:%M:%S"), type(e).__name__, e, flush=True)
            due = min(due, time.time() + 60)
        while time.time() < due:
            time.sleep(min(20, max(.1, due - time.time())))
