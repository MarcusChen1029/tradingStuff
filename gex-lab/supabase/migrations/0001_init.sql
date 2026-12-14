-- GEX Lab: schema for option-chain gamma levels, paper bots and their records.
-- Writes come only from edge functions (service role). The web page reads with the
-- publishable key, so every table is RLS-on with a read-only policy.

create extension if not exists pg_cron;
create extension if not exists pg_net;

-- ---------- markets ----------
create table public.symbols (
  symbol          text primary key,
  name            text not null,
  asset_class     text not null check (asset_class in ('etf','stock','crypto')),
  options_source  text not null check (options_source in ('alpaca','deribit')),
  trade_symbol    text not null,          -- symbol used for quotes / fills
  can_short       boolean not null default true,
  sort            int not null default 0,
  active          boolean not null default true
);

insert into public.symbols (symbol, name, asset_class, options_source, trade_symbol, can_short, sort) values
  ('SPY',  'S&P 500 ETF',              'etf',    'alpaca',  'SPY',     true,  1),
  ('QQQ',  'Nasdaq-100 ETF',           'etf',    'alpaca',  'QQQ',     true,  2),
  ('IWM',  'Russell 2000 ETF',         'etf',    'alpaca',  'IWM',     true,  3),
  ('GLD',  'Gold ETF',                 'etf',    'alpaca',  'GLD',     true,  4),
  ('SLV',  'Silver ETF',               'etf',    'alpaca',  'SLV',     true,  5),
  ('USO',  'Oil ETF',                  'etf',    'alpaca',  'USO',     true,  6),
  ('TLT',  '20+ Year Treasury ETF',    'etf',    'alpaca',  'TLT',     true,  7),
  ('NVDA', 'NVIDIA',                   'stock',  'alpaca',  'NVDA',    true,  8),
  ('TSLA', 'Tesla',                    'stock',  'alpaca',  'TSLA',    true,  9),
  ('AAPL', 'Apple',                    'stock',  'alpaca',  'AAPL',    true, 10),
  ('AMZN', 'Amazon',                   'stock',  'alpaca',  'AMZN',    true, 11),
  ('META', 'Meta Platforms',           'stock',  'alpaca',  'META',    true, 12),
  ('MSTR', 'Strategy (BTC proxy)',     'stock',  'alpaca',  'MSTR',    true, 13),
  ('BTC',  'Bitcoin',                  'crypto', 'deribit', 'BTC/USD', false, 14),
  ('ETH',  'Ether',                    'crypto', 'deribit', 'ETH/USD', false, 15);

-- ---------- GEX levels ----------
-- One row per collector run per symbol (every 15 min while that market trades).
-- profile (per-strike GEX) is filled about once an hour to keep the table small.
create table public.level_snapshots (
  id             bigserial primary key,
  symbol         text not null references public.symbols(symbol),
  ts             timestamptz not null default now(),
  spot           double precision not null,
  net_gex        double precision not null,   -- $ dealer gamma per 1% move (calls +, puts -)
  call_gex       double precision not null,
  put_gex        double precision not null,   -- stored as a positive size
  gamma_flip     double precision,            -- spot where net GEX crosses zero (null if none in range)
  call_wall      double precision,
  put_wall       double precision,
  regime         text not null check (regime in ('long_gamma','short_gamma')),
  atm_iv         double precision,
  expected_move  double precision,            -- 1-day 1-sigma move in price units
  contracts      int not null,
  total_oi       double precision not null,
  source         text not null,
  profile        jsonb                        -- [{k, coi, poi, cg, pg}] per strike, hourly
);
create index level_snapshots_symbol_ts on public.level_snapshots (symbol, ts desc);

create view public.latest_levels with (security_invoker = on) as
  select distinct on (symbol)
    id, symbol, ts, spot, net_gex, call_gex, put_gex, gamma_flip, call_wall, put_wall,
    regime, atm_iv, expected_move, contracts, total_oi, source
  from public.level_snapshots
  order by symbol, ts desc;

create view public.latest_profiles with (security_invoker = on) as
  select distinct on (symbol) symbol, ts, spot, gamma_flip, call_wall, put_wall, profile
  from public.level_snapshots
  where profile is not null
  order by symbol, ts desc;

-- Raw option chains, gzipped JSON in the public 'chains' bucket, once per symbol per day.
create table public.raw_archives (
  symbol  text not null references public.symbols(symbol),
  day     date not null,
  path    text not null,
  bytes   int not null,
  rows    int not null,
  created_at timestamptz not null default now(),
  primary key (symbol, day)
);

-- Every collector / bot run, so the page can show health.
create table public.runs (
  id       bigserial primary key,
  job      text not null,          -- 'collector' | 'bot'
  symbol   text,
  ts       timestamptz not null default now(),
  ok       boolean not null,
  message  text,
  ms       int
);
create index runs_ts on public.runs (ts desc);

-- ---------- paper bots (own ledger) ----------
create table public.bots (
  id           text primary key,
  name         text not null,
  description  text not null,
  start_cash   double precision not null default 100000,
  cash         double precision not null default 100000,
  started_at   timestamptz not null default now()
);
insert into public.bots (id, name, description) values
  ('gex',     'GEX bot',      'Long gamma: fade toward the walls. Short gamma: follow the move. Rules v1, fixed before trading.'),
  ('control', 'Random control','Trades at the same moments as the GEX bot, coin-flip direction. GEX must beat this.'),
  ('hold',    'Buy and hold', 'Equal-weight buy of every market on its first quote, never sells.');

create table public.positions (
  bot_id      text not null references public.bots(id),
  symbol      text not null references public.symbols(symbol),
  qty         double precision not null,      -- negative = short
  avg_price   double precision not null,
  opened_at   timestamptz not null default now(),
  mode        text,                           -- 'revert' | 'momentum' | 'random' | 'hold'
  target      double precision,
  stop        double precision,
  primary key (bot_id, symbol)
);

create table public.trades (
  id          bigserial primary key,
  bot_id      text not null references public.bots(id),
  symbol      text not null references public.symbols(symbol),
  ts          timestamptz not null default now(),
  side        text not null check (side in ('buy','sell')),
  qty         double precision not null,
  price       double precision not null,
  fee         double precision not null default 0,
  action      text not null check (action in ('open','close')),
  reason      text not null,
  realized_pnl double precision,              -- on closes
  regime      text,
  spot        double precision,
  gamma_flip  double precision,
  call_wall   double precision,
  put_wall    double precision
);
create index trades_bot_ts on public.trades (bot_id, ts desc);

create table public.equity_snapshots (
  bot_id          text not null references public.bots(id),
  ts              timestamptz not null default now(),
  cash            double precision not null,
  positions_value double precision not null,
  equity          double precision not null,
  open_positions  int not null,
  primary key (bot_id, ts)
);

-- ---------- read-only access for the page ----------
do $$
declare t text;
begin
  foreach t in array array['symbols','level_snapshots','raw_archives','runs','bots','positions','trades','equity_snapshots']
  loop
    execute format('alter table public.%I enable row level security', t);
    execute format('create policy "public read" on public.%I for select to anon, authenticated using (true)', t);
  end loop;
end $$;

-- ---------- storage for raw chains ----------
insert into storage.buckets (id, name, public) values ('chains', 'chains', true)
  on conflict (id) do nothing;

-- ---------- scheduler plumbing ----------
create schema if not exists private;
revoke all on schema private from public, anon, authenticated;

create table private.config (key text primary key, value text not null);
insert into private.config (key, value) values
  ('cron_secret', replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '')),
  ('functions_url', 'https://fxiotbvcknkqfjvdjjgx.supabase.co/functions/v1');

-- Edge functions call this (service role) to check the x-cron-secret header.
create function public.verify_cron_secret(s text) returns boolean
  language sql stable security definer set search_path = ''
as $$ select exists (select 1 from private.config where key = 'cron_secret' and value = s) $$;
revoke execute on function public.verify_cron_secret(text) from public, anon, authenticated;
grant execute on function public.verify_cron_secret(text) to service_role;

create function private.call_fn(path text) returns bigint
  language sql security definer set search_path = ''
as $$
  select net.http_post(
    url := (select value from private.config where key = 'functions_url') || '/' || path,
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'x-cron-secret', (select value from private.config where key = 'cron_secret')),
    body := '{}'::jsonb,
    timeout_milliseconds := 120000)
$$;

-- Crypto every run; US symbols only on weekdays 09:30-16:15 New York time
-- (the collector also asks Alpaca's clock, which covers holidays).
create function private.dispatch_collect() returns int
  language plpgsql security definer set search_path = ''
as $$
declare s record; n int := 0; ny timestamp := now() at time zone 'America/New_York';
begin
  for s in select symbol, asset_class from public.symbols where active order by sort loop
    if s.asset_class = 'crypto'
       or (extract(isodow from ny) between 1 and 5 and ny::time between time '09:30' and time '16:15') then
      perform private.call_fn('collector?symbol=' || s.symbol);
      n := n + 1;
    end if;
  end loop;
  return n;
end $$;

select cron.schedule('gex-collect', '*/15 * * * *', 'select private.dispatch_collect()');
select cron.schedule('gex-bot',     '2-59/5 * * * *', 'select private.call_fn(''bot'')');
select cron.schedule('gex-cleanup', '17 3 * * *',
  $$delete from cron.job_run_details where end_time < now() - interval '3 days';
    delete from public.runs where ts < now() - interval '30 days'$$);
