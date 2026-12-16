# Candle stats on GitHub

The laptop no longer has to be on. GitHub runs one update cycle every 15 minutes, keeps every
prediction in a branch of this repository and puts the page on GitHub Pages. `start.bat` on
the laptop works as before, with its own record in `data/predictions.db`; the two records are
separate and the cloud never writes the laptop's file.

## What runs where and when

`.github/workflows/candle-cloud.yml`, job `record`, on GitHub's free Ubuntu machines:

| Step | What |
|---|---|
| 10, 25, 40 and 55 minutes past each hour (UTC) | GitHub starts the run, 5 minutes before a quarter hour |
| Start | Restore the candle files from the Actions cache, read the log branch into a fresh database |
| Quarter hour + 3 s | `update.py --once --wait-max 420` waits for the candle to open, then runs one cycle (about 10 s; the daily check a few minutes) |
| After the cycle | `record.py export` writes the day files; one commit to the log branch |
| Then | Job `publish` puts `web/` on Pages (runs on `main` only) |

Each run's summary (Actions tab, open the run) shows the cron slot it belongs to, when it
really started, how long it waited, how long the cycle took and the export line. That is how
to see how punctual GitHub is. The slot is taken from the cron line that started the run (one
line per slot), so it is right for any delay under an hour; runs started by hand or by a push
have no slot.

## The log

Branch `cloud-data`, one file a day: `log/YYYY/MM/DD.csv`, by the UTC day of the candle's open,
one row per prediction. The same rules as on the laptop: a row is written only while its
candle is open and never changes afterwards, except that `o` and `c` are filled in once after
the close; nothing is filled in for times the workflow did not run. `record.py export` refuses
to write (and the run stops before committing) if a row would be lost or changed. The cloud log
started empty; it does not contain the laptop's rows. Do not edit the branch by hand.

## Stop and start

Stop: Actions tab, `candle-cloud`, `...`, Disable workflow. Or `gh workflow disable candle-cloud`.
Start again: Enable workflow there, or `gh workflow enable candle-cloud`. Nothing is lost;
the log just has a gap for the time it was off.

A run on any branch other than `main` (Run workflow on another branch) is a test: it writes
`cloud-data-test`, waits up to 600 s and publishes nothing.

## Cost and limits

- Free while the repository is public. Everything in it can be read by anyone: the code, the
  log and the page.
- About 96 runs a day, each a few minutes, mostly waiting for the quarter hour.
- GitHub can start a run late or skip one, most often at the top of the hour. A run that starts
  after the quarter hour runs at once; if that is more than about 6½ minutes after its cron
  time (the steps before the cycle take about half a minute), its rows are more than 120 s
  after the open and count as late. A skipped run leaves those candles
  missing. Neither is ever made to look on time.
- GitHub switches schedules off after 60 days without activity in a public repository (whether
  the workflow's own log commits count is not documented). Once off, Enable workflow starts it again.

## Changing the lead time

Both numbers are in `candle-cloud.yml`. The four cron lines (`10 * * * *`, `25 * * * *`,
`40 * * * *`, `55 * * * *`) set when GitHub is asked to start (now 5 minutes before the
quarter hour); change all four, and keep one minute per line, because the summary reads the
slot from the line that started the run. `WAIT_MAX` (live 420 s) is how far ahead a run still
waits for the next quarter hour instead of running at once; keep it about 2 minutes above the
lead time. For 3 minutes: cron lines `12`, `27`, `42`, `57` (`12 * * * *` and so on) and
`WAIT_MAX` 300. A longer lead catches more late starts; it only costs waiting time.
