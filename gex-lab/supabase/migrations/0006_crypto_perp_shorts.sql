-- Crypto shorts: Alpaca spot crypto cannot be shorted, so BTC and ETH shorts are simulated perpetual-futures
-- shorts (0.05% fee per side, see bot/index.ts). Funding over the hold is settled on the close trade:
-- funding = cost to the bot in USD (negative = received). Null on opens, longs and US trades.
alter table public.trades add column if not exists funding double precision;

update public.symbols set can_short = true where symbol in ('BTC', 'ETH');
