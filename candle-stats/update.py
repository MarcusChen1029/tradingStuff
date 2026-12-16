"""Keep web/stats.js current: after every 15-minute candle, fetch it and rebuild the tables.

start.bat runs this next to the page. Close its window to stop.
`python update.py --once [--wait-max SECONDS]` runs one cycle and exits, for a timer that starts it
(the cloud copy on GitHub). CANDLE_LOCK_PORT moves the lock off 51815, for tests.
"""
import argparse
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
RUNNING = "The updater is already running."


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


def failed(e):
    """Say why a cycle stopped, on screen and in update.log."""
    print(time.strftime("%H:%M:%S"), type(e).__name__, e, flush=True)
    try:
        note(f"cycle failed: {type(e).__name__}: {e}")
    except OSError:
        pass


def lock():
    """The socket that keeps a second updater out, or None when one runs already."""
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", int(os.environ.get("CANDLE_LOCK_PORT") or 51815)))
    except OSError:
        s.close()
        return None
    return s


def sleep_until(due):
    while time.time() < due:
        time.sleep(min(20, max(.1, due - time.time())))


def pause(now, most):
    """Seconds to sleep before a --once cycle: until 3 s after the next quarter hour (UTC) when that
    quarter hour is at most `most` seconds away, else 0.

    Within the first 3 s after a quarter hour that quarter hour still counts as the next one: its bars
    are not served yet, so a cycle then would miss the candle that just opened."""
    due = ((now - 3) // STEP + 1) * STEP + 3
    return due - now if due - 3 - now <= most else 0.0


def once(most=None):
    """One cycle for a timer. 0: it ran (markets that could not be updated are only listed); 1: it raised."""
    if most is not None:
        now = time.time()
        wait = pause(now, most)
        if wait:
            print(f"once: waiting {wait:.1f} s, until {time.strftime('%H:%M:%S', time.gmtime(now + wait))} UTC", flush=True)
            sleep_until(now + wait)
        else:
            print(f"once: running at once, the next quarter hour is {STEP - now % STEP:.1f} s away "
                  f"(more than {most:g} s)", flush=True)
    try:
        cycle()
    except Exception as e:
        failed(e)
        return 1
    return 0


def loop():
    print("Updating after every 15-minute candle. Close this window to stop.", flush=True)
    while True:
        due = (time.time() // STEP + 1) * STEP + 3
        try:
            cycle()
        except Exception as e:                 # no network, for example: try again in a minute
            failed(e)
            due = min(due, time.time() + 60)
        sleep_until(due)


def main(argv=None):
    p = argparse.ArgumentParser(description="Refresh web/stats.js after every 15-minute candle.")
    p.add_argument("--once", action="store_true", help="run one cycle and exit")
    p.add_argument("--wait-max", type=float, metavar="SECONDS",
                   help="with --once: if the next quarter hour is at most this far, wait until 3 s after it")
    a = p.parse_args(argv)
    if a.wait_max is not None and (not a.once or a.wait_max < 0):
        p.error("--wait-max needs --once and a number of seconds of 0 or more")
    held = lock()                              # only one updater at a time
    if held is None:
        if not a.once:
            sys.exit(RUNNING)
        print(RUNNING, file=sys.stderr, flush=True)
        return 2
    with held:
        return once(a.wait_max) if a.once else loop()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
