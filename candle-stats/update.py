"""Keep web/stats.js current: after every 15-minute candle, fetch it and rebuild the tables.

start.bat runs this next to the page. Close its window to stop.
"""
import contextlib
import io
import os
import socket
import sys
import time

import analyze
import fetch

STEP = 15 * 60
LOG = fetch.DATA / "update.log"
KEEP = 2000                                    # lines of update.log


def note(line, keep=KEEP):
    """Add one line to data/update.log and keep only the newest `keep` lines."""
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) + "  " + line.replace("\n", " ") + "\n")
    lines = LOG.read_text(encoding="utf-8").splitlines(keepends=True)
    if len(lines) > keep * 1.1:
        tmp = LOG.with_name(LOG.name + ".tmp")
        tmp.write_text("".join(lines[-keep:]), encoding="utf-8")
        os.replace(tmp, LOG)


def cycle():
    t0 = time.time()
    with contextlib.redirect_stdout(io.StringIO()):
        failed = fetch.refresh()
    t1 = time.time()
    res = analyze.run()
    end = time.strftime("%m/%d %H:%M", time.localtime(res["end"] / 1000))
    print(f"{time.strftime('%H:%M:%S')}  statistics up to {end}  (download {t1 - t0:.0f}s, tables {time.time() - t1:.0f}s)"
          + (f"  not updated: {', '.join(failed)}" if failed else ""), flush=True)
    log = res.get("recorded")
    try:
        note(f"fetch {t1 - t0:.0f}s  analysis {time.time() - t1:.0f}s  not updated: {', '.join(failed) or '-'}  "
             f"prediction log: {'written' if log is True else 'not written' if log is None else 'error ' + log}"
             + (f" {res['log_wait']}s after the bars were read" if log is True and res.get("log_wait") is not None else ""))
    except OSError as e:                       # the log is a help, not a reason to run the cycle again
        print("update.log not written:", e, flush=True)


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
            try:
                note(f"cycle failed: {type(e).__name__}: {e}")
            except OSError:
                pass
            due = min(due, time.time() + 60)
        while time.time() < due:
            time.sleep(min(20, max(.1, due - time.time())))
