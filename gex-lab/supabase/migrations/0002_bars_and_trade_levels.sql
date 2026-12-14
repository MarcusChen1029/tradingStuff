-- 5-minute candles for the charts, and each opening trade's take-profit / stop-loss
-- so the page can draw position boxes after the position is closed.

alter table public.trades add column target double precision;
alter table public.trades add column stop   double precision;

create table public.bars (
  symbol  text not null references public.symbols(symbol),
  ts      timestamptz not null,           -- bar start, 5-minute bars
  o double precision not null,
  h double precision not null,
  l double precision not null,
  c double precision not null,
  v double precision not null default 0,
  primary key (symbol, ts)
);

alter table public.bars enable row level security;
create policy "public read" on public.bars for select to anon, authenticated using (true);

-- keep 60 days of candles
select cron.schedule('gex-bars-cleanup', '23 3 * * *',
  $$delete from public.bars where ts < now() - interval '60 days'$$);
