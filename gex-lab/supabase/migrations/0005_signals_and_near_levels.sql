-- Signal scoring and near-expiry levels.
--
-- near_levels: the same levels as level_snapshots, but computed only from options that expire
--   within 30 days. Kept in a separate table so the paper bots and the page keep reading
--   level_snapshots exactly as before.
-- signals: every moment a strategy variant would open a trade, on either level set, whether or
--   not a bot can take it (one per variant / level set / market per 60 minutes). The bot fills in
--   where price went 15 min, 1 h and 4 h later, and whether target or stop came first.

create table public.near_levels (
  id            bigserial primary key,
  symbol        text not null references public.symbols(symbol),
  ts            timestamptz not null default now(),
  spot          double precision,
  net_gex       double precision,
  call_gex      double precision,
  put_gex       double precision,
  gamma_flip    double precision,
  call_wall     double precision,
  put_wall      double precision,
  regime        text,
  atm_iv        double precision,
  expected_move double precision,
  contracts     int,
  total_oi      double precision,
  max_dte       int not null default 30
);
create index near_levels_symbol_ts on public.near_levels (symbol, ts desc);

create table public.signals (
  id          bigserial primary key,
  ts          timestamptz not null default now(),
  symbol      text not null references public.symbols(symbol),
  variant     text not null,                                   -- strategy.ts Variant
  levels      text not null check (levels in ('all', 'near30')),
  dir         smallint not null check (dir in (-1, 1)),
  mode        text not null,                                   -- 'revert' | 'momentum'
  entry       double precision not null,                       -- mid price at the signal
  target      double precision,
  stop        double precision,
  em          double precision,                                -- expected move at the signal
  regime      text,
  reason      text,
  level_ts    timestamptz,
  ret_15m     double precision,                                -- signed by dir, fraction of entry, before costs
  ret_1h      double precision,
  ret_4h      double precision,
  first_hit   text check (first_hit in ('target', 'stop', 'neither')),  -- within 4 h
  scored_at   timestamptz                                      -- set once all horizons are filled
);
create index signals_variant_levels_ts on public.signals (variant, levels, ts);
create index signals_symbol_ts on public.signals (symbol, ts desc);
create index signals_unscored on public.signals (ts) where scored_at is null;

alter table public.near_levels enable row level security;
create policy "public read" on public.near_levels for select to anon, authenticated using (true);
alter table public.signals enable row level security;
create policy "public read" on public.signals for select to anon, authenticated using (true);
