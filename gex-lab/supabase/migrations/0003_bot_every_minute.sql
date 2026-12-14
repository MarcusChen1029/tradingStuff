-- Run the paper bot every minute instead of every 5 (catches moves, targets and stops sooner).
-- The bot still writes an equity point only every 5 minutes or right after a trade.
select cron.alter_job(
  job_id   := (select jobid from cron.job where jobname = 'gex-bot'),
  schedule := '* * * * *'
);
