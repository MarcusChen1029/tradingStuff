"""Revive the candle-cloud chain when it has stopped. Run by .github/workflows/candle-watchdog.yml.

python candle_watchdog.py --repo OWNER/NAME --ref main [--dry-run]

- candle-cloud not active (Disable workflow was pressed): do nothing.
- a run of candle-cloud on the ref is queued, pending, waiting, requested or in progress: the chain
  is alive, do nothing.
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

WORKFLOW = "candle-cloud.yml"
ALIVE = {"queued", "pending", "waiting", "requested", "in_progress"}
QUIET = 20 * 60                       # seconds since the newest run before the chain counts as broken


def gh_json(*args):
    out = subprocess.run(["gh", "api", *args], check=True, capture_output=True, text=True, encoding="utf-8")
    return json.loads(out.stdout)


def decide(state, runs, now):
    """(start?, reason) from the workflow state, the newest runs on the ref (API order) and now (aware UTC)."""
    if state != "active":
        return False, f"candle-cloud is {state}: nothing to do"
    alive = [r for r in runs if r["status"] in ALIVE]
    if alive:
        return False, "chain alive: " + ", ".join(f"run {r['id']} {r['status']}" for r in alive)
    if not runs:
        return True, "no run on this ref at all"
    newest = max(runs, key=lambda r: r["created_at"])
    age = (now - dt.datetime.fromisoformat(newest["created_at"].replace("Z", "+00:00"))).total_seconds()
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
