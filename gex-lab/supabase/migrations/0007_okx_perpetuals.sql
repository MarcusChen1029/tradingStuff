-- Every market is now paper-traded as an OKX USDT-margined perpetual (the owner trades on OKX):
-- OKX quotes and 5-minute candles, 0.05% taker fee per side, funding settled at each OKX funding time.
-- GEX levels still come from the underlying's options (Alpaca / Deribit). GLD and SLV have no OKX perpetual,
-- so they trade as gold (XAU) and silver (XAG) perpetuals: okx_ratio converts an OKX price into level units
-- (level price = OKX price x okx_ratio), measured by the bot while the US market is open. It is 1 for every
-- market whose perpetual tracks the underlying itself.

alter table public.symbols
  add column if not exists okx_inst  text,
  add column if not exists okx_ratio double precision,
  add column if not exists okx_since timestamptz;

update public.symbols set okx_inst = symbol || '-USDT-SWAP', okx_ratio = 1, okx_since = now()
  where symbol in ('SPY', 'QQQ', 'IWM', 'TLT', 'USO', 'AAPL', 'AMZN', 'META', 'MSTR', 'NVDA', 'TSLA', 'BTC', 'ETH');
update public.symbols set okx_inst = 'XAU-USDT-SWAP', okx_ratio = null, okx_since = now() where symbol = 'GLD';
update public.symbols set okx_inst = 'XAG-USDT-SWAP', okx_ratio = null, okx_since = now() where symbol = 'SLV';
update public.symbols set can_short = true; -- perpetuals can always be shorted

-- Positions: venue 'alpaca' marks the ones opened before the switch. The bot closes old GLD / SLV ones at the
-- Alpaca price (their units differ); the others carry on as OKX positions. funding = USD paid so far
-- (negative = received), funded_to = the last funding time already settled.
alter table public.positions
  add column if not exists venue     text not null default 'alpaca',
  add column if not exists funding   double precision not null default 0,
  add column if not exists funded_to timestamptz;
update public.positions set funded_to = now() where funded_to is null;
alter table public.positions alter column venue set default 'okx';

-- Candles are OKX candles from now on. GLD / SLV candles were in ETF units: drop them (the bot backfills
-- 7 days of XAU / XAG candles), and give up on their unscored signals, whose entry prices are in ETF units.
delete from public.bars where symbol in ('GLD', 'SLV');
update public.signals set scored_at = now() where symbol in ('GLD', 'SLV') and scored_at is null;

-- Latest candle close per market, for marking open positions on the page.
create or replace view public.latest_bars with (security_invoker = on) as
  select s.symbol, b.ts, b.c
  from public.symbols s
  cross join lateral (select ts, c from public.bars where bars.symbol = s.symbol order by ts desc limit 1) b;
grant select on public.latest_bars to anon, authenticated;
