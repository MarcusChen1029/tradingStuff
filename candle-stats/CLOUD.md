# Candle stats on GitHub

The laptop no longer has to be on. GitHub runs one update cycle every 15 minutes, keeps every
prediction in a branch of this repository and puts the page on GitHub Pages. `start.bat` on
the laptop works as before, with its own record in `data/predictions.db`; the two records are
separate and the cloud never writes the laptop's file.

## How it runs: a chain, not a timetable

The first version asked GitHub to start the workflow on a schedule (cron, every 15 minutes).
On 2026-12-17 that schedule did not start a single run for more than five hours after it was
switched on, while runs started by hand always worked; GitHub is known to do this with new
schedules. So the workflow no longer depends on GitHub's schedule. It is a chain instead:
every run starts the next run itself, and nothing on the laptop is needed.

`.github/workflows/candle-cloud.yml`, on GitHub's free Ubuntu machines:

| When | What |
|---|---|
| Right after a cycle (a quarter hour + about 15 s) | The run starts its successor ("link") with `gh workflow run`, before it writes the log |
| The next 11 minutes | The successor waits in its first job `gate`. The Actions tab shows it as **Waiting**: an environment wait timer holds it, no machine is used and nothing is billed |
| About 11½ minutes after the start | Job `record` gets a machine, restores the candle files and reads the log branch (about 25 s) |
| About 2 minutes before the quarter hour | `update.py --once --wait-max 480` waits for the candle to open |
| Quarter hour + 3 s | One cycle (about 10 s; after a long pause it catches up, a few minutes) |
| Then | It starts the next link, writes the day files, makes one commit to the log branch; job `publish` puts `web/` on Pages |

The chain keeps itself on time. Each link waits for the quarter hour before it starts the next
one, so a link that arrives early simply waits a little longer; a link that arrives after the
quarter hour (at most 480 s after it) runs at once, and the next one is on time again. A row
counts as on time when it is written within 120 s after its candle opened.

Measured on 2026-12-17 in test runs. With a 12-minute timer the links reached the cycle step 39
and 135 s before the quarter hour, and once 89 s after it (that link followed a run that had to
catch up 3 hours of data, a 4-minute cycle); its rows were still on time (96 s after the open).
Because a live run also publishes the page (about 20 s more before its successor may start), the
timer is now 11 minutes: the links then reached the cycle step 141 s before the quarter hour and
wrote their rows 7 s after the open; a link that followed a late start reached it 37 s after and
wrote its rows 43 s after the open, and the next one was early again.

Each run's summary (Actions tab, open the run) shows when the cycle step was reached and how
far that was from the quarter hour, how long it waited, how long the cycle took, what it did
about the next link and the export line. The run's title says who started it: `link after run
N` (the chain), `started by hand` or `started by the watchdog`.

## Waiting, environments and the watchdog

- **Waiting** in the Actions tab is normal: that is the next link inside its 11-minute timer.
  There is always one run either Waiting or In progress while the chain is alive.
- **Environments** (Settings, Environments): `tick` (live, used by `main`) and `tick-test` (test
  runs on other branches). Each has only a wait timer of 11 minutes; no secrets, no reviewers.
  The timer is the pause between two cycles: change it there, not in the workflow. One minute
  less makes each link arrive a minute earlier; keep it between 10 and 12. The workflow uses
  them with `deployment: false`, so they create no deployment records (checked: none).
- **candle-watchdog** (`.github/workflows/candle-watchdog.yml`, logic in
  `.github/scripts/candle_watchdog.py`) runs at minute 37 of every hour and takes a few seconds.
  If `candle-cloud` is enabled but has no run that is Queued, Waiting or In progress, and its
  newest run is more than 20 minutes old, it starts one. It is the only thing left that uses
  GitHub's schedule: when that schedule works, a broken chain comes back within the hour; when
  it does not, press Run workflow once (below).

## Start, stop, come back

Start (also after a break): Actions tab, `candle-cloud`, Run workflow, branch `main`, leave the
fields empty, Run. That run records at once (or waits for the quarter hour when it is less than
8 minutes away) and starts the chain. Pressing it while the chain runs does no harm: there is
never more than one chain, because a run does not start a successor when one is already
waiting, and GitHub keeps at most one running and one queued run.

Stop: Actions tab, `candle-cloud`, `...`, Disable workflow (or `gh workflow disable
candle-cloud`). A link that is already Waiting is not stopped by this: when its timer ends it
still runs one cycle and publishes, then sees that the workflow is disabled and starts no
successor. So up to about 15 minutes after Disable, one more run may appear and finish. To stop
that one too, open it and Cancel run while it is still Waiting. Cancelling a run alone, without
Disable, does not reliably stop the chain (a run that is already recording still starts its
successor), so always Disable.

Start again after a stop: Enable workflow, then Run workflow once. Enable alone does not start
anything (except the watchdog, within the hour, when GitHub's schedule works). Nothing is lost;
the log just has a gap for the time it was off.

A run on any branch other than `main` (Run workflow on another branch) is a test: it writes
`cloud-data-test`, uses `tick-test`, publishes nothing, and it chains only as many times as its
`links` field says (empty = once, no chain). `fail = yes` makes its cycle fail on purpose.

## The log

Branch `cloud-data`, one file a day: `log/YYYY/MM/DD.csv`, by the UTC day of the candle's open,
one row per prediction. The same rules as on the laptop: a row is written only while its
candle is open and never changes afterwards, except that `o` and `c` are filled in once after
the close; nothing is filled in for times the workflow did not run. `record.py export` refuses
to write (and the run stops before committing) if a row would be lost or changed. The cloud log
started empty; it does not contain the laptop's rows. Do not edit the branch by hand.

## Cost and limits

- Free while the repository is public. Everything in it can be read by anyone: the code, the
  log and the page.
- About 96 runs a day, each about three minutes on a machine (the 11 minutes of Waiting
  cost nothing), plus 24 watchdog runs of a few seconds.
- If GitHub is slow to hand out a machine, a link can be late; up to about 100 s after the
  quarter hour still gives rows on time, later ones count as late and are never made to look on
  time. If GitHub has an outage the chain can break; the watchdog or one press of Run workflow
  brings it back.
- GitHub switches schedules off after 60 days without activity in a public repository. That
  only affects the watchdog; the chain itself does not use a schedule.
