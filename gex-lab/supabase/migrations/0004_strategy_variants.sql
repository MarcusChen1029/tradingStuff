-- Six GEX strategy variants, each paired with its own coin-flip control.
-- v1 keeps its ids ('gex', 'control') and history; the new pairs start fresh with $100k.

alter table public.bots add column role text not null default 'strategy'
  check (role in ('strategy', 'control', 'hold'));
alter table public.bots add column variant text;            -- rule set id, strategies only
alter table public.bots add column control_for text references public.bots(id);
alter table public.bots add column sort int not null default 100;

update public.bots set role = 'strategy', variant = 'v1', sort = 10,
  name = 'GEX v1', description = 'Long gamma: fade toward the walls. Short gamma: follow the move. Rules v1, fixed before trading.'
  where id = 'gex';
update public.bots set role = 'control', control_for = 'gex', sort = 11,
  name = 'Control for v1' where id = 'control';
update public.bots set role = 'hold', sort = 1 where id = 'hold';

insert into public.bots (id, name, description, role, variant, sort) values
  ('buffer', 'Flip buffer', 'v1, but a regime only counts after two readings in a row and with price at least 0.25 expected moves from the flip.', 'strategy', 'buffer', 20),
  ('calm',   'Calm only',   'Only the long-gamma trades: buy near the put wall, short near the call wall.', 'strategy', 'calm', 30),
  ('wild',   'Wild only',   'Only the short-gamma trades: follow a move of 0.3 expected moves in about an hour.', 'strategy', 'wild', 40),
  ('scalp',  'Quick scalp', 'v1 entries with take-profit and stop-loss half as far.', 'strategy', 'scalp', 50),
  ('contra', 'Contrarian',  'The exact opposite of v1: same moments, other direction, its stop is v1''s target.', 'strategy', 'contra', 60);

insert into public.bots (id, name, description, role, control_for, sort)
select 'ctl_' || id, 'Control for ' || name,
       'Trades at the same moments as ' || name || ', coin-flip direction. ' || name || ' must beat this.',
       'control', id, sort + 1
from public.bots where id in ('buffer', 'calm', 'wild', 'scalp', 'contra');
