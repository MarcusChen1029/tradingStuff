"""Revive the candle-cloud chain when it has stopped. Run by .github/workflows/candle-watchdog.yml.

python candle_watchdog.py --repo OWNER/NAME --ref main [--dry-run]

- candle-cloud not active (Disable workflow was pressed): do nothing.
- a run of candle-cloud on the ref is in progress, or queued, pending, waiting or requested and
  created less than 30 minutes ago: the chain is alive, do nothing. (A run that has not started
  after 30 minutes is stuck and does not count; the chain's own runs ignore it in the same way.)
- otherwise, if the newest run on the ref was created more than 20 minutes ago (or there is none):
  start one run (no wait input, so it records at once and starts the chain again).
--dry-run says what it would do and starts nothing. Needs `gh` signed in (GH_TOKEN on Actions).
Prints one line starting with "watchdog:"; exit 0 unless gh fails.
"""
import argparse
import datetime as dt
import json
import subprocess
import sys
import time

WORKFLOW = "candle-cloud.yml"
NOT_STARTED = {"queued", "pending", "waiting", "requested"}
STUCK = 30 * 60                       # seconds after which a run that has not started counts as stuck
QUIET = 20 * 60                       # seconds since the newest run before the chain counts as broken


def gh_json(*args):
    for i in range(3):                # one passing API error must not skip the check
        out = subprocess.run(["gh", "api", *args], capture_output=True, text=True, encoding="utf-8")
        if out.returncode == 0:
            return json.loads(out.stdout)
        if i < 2:
            time.sleep(10)
    out.check_returncode()


def age_s(run, now):
    return (now - dt.datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))).total_seconds()


def decide(state, runs, now):
    """(start?, reason) from the workflow state, the newest runs on the ref (API order) and now (aware UTC)."""
    if state != "active":
        return False, f"candle-cloud is {state}: nothing to do"
    alive = [r for r in runs if r["status"] == "in_progress"
             or (r["status"] in NOT_STARTED and age_s(r, now) < STUCK)]
    if alive:
        return False, "chain alive: " + ", ".join(f"run {r['id']} {r['status']}" for r in alive)
    if not runs:
        return True, "no run on this ref at all"
    newest = max(runs, key=lambda r: r["created_at"])
    age = age_s(newest, now)
    if age <= QUIET:
        return False, f"no run alive, but the newest (run {newest['id']}, {newest['conclusion']}) is only {age:.0f} s old"
    return True, f"no run alive and the newest (run {newest['id']}, {newest['conclusion']}) is {age:.0f} s old"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", required=True)
    p.add_argument("--ref", default="main")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    api = f"repos/{a.repo}/actions/workflows/{WORKFLOW}"
    state = gh_json(api)["state"]
    runs = [] if state != "active" else gh_json(f"{api}/runs?branch={a.ref}&per_page=30")["workflow_runs"]
    start, why = decide(state, runs, dt.datetime.now(dt.timezone.utc))
    if not start:
        print(f"watchdog: {why}", flush=True)
        return 0
    if a.dry_run:
        print(f"watchdog: would start one run on {a.ref} ({why})", flush=True)
        return 0
    subprocess.run(["gh", "workflow", "run", WORKFLOW, "--repo", a.repo, "--ref", a.ref, "-f", "parent=watchdog"],
                   check=True)
    print(f"watchdog: started one run on {a.ref} ({why})", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
