# cloud-data-test

A TEST copy of the prediction log of candle-stats, written by the candle-cloud workflow every 15 minutes.
log/YYYY/MM/DD.csv holds one row per prediction whose candle opened on that UTC day.
A row is added only while its candle is open and never changes, except that o and c
are filled in once after the close. Written by the workflow only; see candle-stats/CLOUD.md.
