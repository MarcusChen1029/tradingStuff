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
| A quarter hour − 5 s | Job `next` of the run starts its successor ("link") with `gh workflow run` |
| The next 11 minutes | The successor waits in its first job `gate`. The Actions tab shows it as **Waiting**: an environment wait timer holds it, no machine is used and nothing is billed |
| About 11½ minutes after the start | Job `record` gets a machine, restores the candle files and reads the log branch (about 25 s); job `next` gets a second machine |
| About 3 minutes before the next quarter hour | `update.py --once --wait-max 480` waits for the candle to open; `next` waits until 5 s before it |
| Quarter hour − 5 s | `next` starts the following link (see the first line) |
| Quarter hour + 3 s | One cycle (about 10 s; after a long pause it catches up, a few minutes; the first cycle of each UTC day also recomputes the statistics, about 10 minutes) |
| Then | It writes the day files, makes one commit to the log branch; job `publish` puts `web/` on Pages |

The chain keeps itself on time. The next link is started at the quarter hour, not when the cycle
ends, so a slow cycle (such as the daily one), a slow commit or a slow Pages deploy does not make
the next link late. A link that arrives early simply waits a little longer. A link that arrives
after the quarter hour, at most 420 s after it, runs at once and starts its successor at once;
that one arrives about 200 s earlier in its own quarter hour, so after one or two links the
chain is on time again. A link that arrives more than 420 s after the quarter hour waits for the
next quarter hour, so that quarter hour gets no rows at all. A row counts as on time when it is
written within 120 s after its candle opened. Only one cycle runs at a time; if a cycle is still
running when the next link's `record` job starts, that job waits for it.

Measured on 2026-12-17 in test runs with the 11-minute timer. Each link was started 3 s before
the quarter hour, its gate opened 665-670 s later, it reached the cycle step 200-213 s before the
next quarter hour and wrote its rows 7-8 s after the open. This held also when the run before
it had a cycle 300 s longer that then failed (test input `fail`): that run's record job ended
five minutes after its successor had been started, and the successor was on time all the same.
(In the first design the next link was started only after the whole run had ended, so a slow
cycle, such as the daily one of about 10 minutes, made the next one or two links late.)

Each run's summary (Actions tab, open the run) shows, for job `record`, when the cycle step was
reached and how far that was from the quarter hour, how long it waited, how long the cycle took
and the export line; job `next` shows what it did about the next link. The run's title says who started it: `link after run
N` (the chain), `started by hand` or `started by the watchdog`.

## Waiting, environments and the watchdog

- **Waiting** in the Actions tab is normal: that is the next link inside its 11-minute timer.
  There is always one run either Waiting or In progress while the chain is alive.
- **Environments** (Settings, Environments): `tick` (live, used by `main`) and `tick-test` (test
  runs on other branches). Each has only a wait timer of 11 minutes; no secrets, no reviewers.
  The timer is the pause between two cycles: change it there, not in the workflow. One minute
  less makes each link arrive a minute earlier; keep it between 10 and 12. The workflow uses
  them with `deployment: false`, so they create no deployment records (checked: none).
  If an environment is deleted (GitHub then makes a new one without a timer), its timer is set
  to 0, or the repository becomes private (the free plan has no wait timers there; the gate job
  may then also fail, which stops the chain), the timer no longer holds the links. The gate job
  notices a link that was held less than 9 minutes, writes a warning and holds the machine
  itself until 11 minutes after the link was started, so the chain keeps its pace; but it then
  uses a machine for those minutes. Put the timer back in the settings when you see that warning.
- **candle-watchdog** (`.github/workflows/candle-watchdog.yml`, logic in
  `.github/scripts/candle_watchdog.py`) runs at minute 37 of every hour and takes a few seconds.
  If `candle-cloud` is enabled but has no run that is In progress, or Queued or Waiting for less
  than 30 minutes, and its newest run is more than 20 minutes old, it starts one. (A run that has
  sat in Queued for 30 minutes is stuck; the chain's own runs ignore it in the same way.) It is the only thing left that uses
  GitHub's schedule: when that schedule works, a broken chain comes back within the hour; when
  it does not, press Run workflow once (below).

## Start, stop, come back

Start (also after a break): Actions tab, `candle-cloud`, Run workflow, branch `main`, leave the
fields empty, Run. That run records at once (or waits for the quarter hour when it is less than
8 minutes away) and starts the chain. Pressing it while the chain runs does no harm: there is
never more than one chain, because a run does not start a successor when one is already
waiting, or when a newer run is in progress (that one starts it). Best press it between about
7 and 12 minutes past a quarter hour (:07-:12, :22-:27, ...): the run then waits for the quarter
hour and the first link is on time.

Stop: Actions tab, `candle-cloud`, `...`, Disable workflow (or `gh workflow disable
candle-cloud`). A link that is already Waiting is not stopped by this: when its timer ends it
still runs one cycle and publishes, and its job `next` sees that the workflow is disabled and
starts no successor. So up to about 15 minutes after Disable, one more run may appear and
finish. To stop that one too, open it and Cancel run while it is still Waiting. Cancelling a
run alone, without Disable, does not reliably stop the chain (a run whose job `next` has already
started the successor goes on), so always Disable.

Start again after a stop: Enable workflow, then Run workflow once. Enable alone does not start
anything (except the watchdog, within the hour, when GitHub's schedule works). Nothing is lost;
the log just has a gap for the time it was off.

A run on any branch other than `main` (Run workflow on another branch) is a test: it writes
`cloud-data-test`, uses `tick-test`, publishes nothing, and it chains only as many times as its
`links` field says (empty = once, no chain). `fail = yes` makes its cycle step 300 s longer and
then fail on purpose (the next link must still come on time).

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
- About 96 runs a day, each with two machines for about four minutes (`record` and `next`,
  both mostly waiting for the quarter hour; the 11 minutes of Waiting cost nothing), plus 24
  watchdog runs of a few seconds.
- If GitHub is slow to hand out a machine, a link can be late; up to about 100 s after the
  quarter hour still gives rows on time, later ones count as late and are never made to look on
  time; more than 420 s late, that quarter hour gets no rows. If GitHub has an outage the chain can break; the watchdog or one press of Run workflow
  brings it back.
- GitHub switches schedules off after 60 days without activity in a public repository. That
  only affects the watchdog; the chain itself does not use a schedule.
