# GEX Lab

A separate tool from the Trading ML Studio app in this repo. It collects options
gamma-exposure (GEX) levels for 15 markets every 15 minutes, paper-trades them with
three bots that check every minute, and shows everything on a web page. It runs entirely in
the cloud on a free Supabase project, so your laptop can be off.

| Part | Where |
|---|---|
| Database, timers, functions | Supabase project `gex-lab` (`fxiotbvcknkqfjvdjjgx`, Tokyo, free plan) |
| Schema + timers | `supabase/migrations/0001_init.sql` |
| GEX math | `supabase/functions/_shared/gex.ts` |
| Bot rules (v1, fixed before trading) | `supabase/functions/_shared/strategy.ts` |
| Collector / bot | `supabase/functions/collector`, `supabase/functions/bot` |
| Web page | `web/` (static, no build) |

## Markets

SPY, QQQ, IWM, GLD (gold), SLV, USO, TLT, NVDA, TSLA, AAPL, AMZN, META, MSTR use US
options via Alpaca (collected 9:30-16:00 New York, weekdays). BTC and ETH use Deribit's
free options data and run 24/7.

## Add your Alpaca keys (needed for the 13 US markets)

The tool only reads market data from Alpaca; it never sends an order. Your existing
**paper** keys work.

1. Open https://supabase.com/dashboard/project/fxiotbvcknkqfjvdjjgx/functions/secrets
2. Add `ALPACA_KEY_ID` = your paper API key ID
3. Add `ALPACA_SECRET_KEY` = your paper secret key
4. Save. The next 15-minute run during US market hours uses them; the Health view
   on the page shows whether it worked.

## How it works

- **Collector** (every 15 min): pulls the option chain, computes per-strike dealer
  gamma in dollars per 1% move (calls +, puts -), the gamma flip (where net GEX
  crosses zero), the call wall (largest call GEX at/above price), the put wall
  (largest put GEX at/below price), ATM IV and the 1-day expected move. The
  per-strike profile is stored hourly; the raw chain is gzipped to the public
  `chains` bucket once a day.
- **Bots** (every minute; equity saved every 5 min and after each trade), own ledger, $100k each, 1/15 of start cash per position,
  buys at the ask, sells at the bid, crypto pays 0.25% per side:
  - `gex`: long gamma -> fade toward the walls; short gamma -> follow a move of
    0.3 expected moves over the last hour. Exits on target, stop, 48 h, or regime flip.
  - `control`: opens whenever `gex` opens, same market and moment, coin-flip direction.
    GEX only shows skill if it beats this.
  - `hold`: buys every market once and holds.
- Only pg_cron can trigger the functions (a secret header checked in the database).
  The page reads with the publishable key; every table is read-only to it.

## The page online

Live at **https://marcuschen1029.github.io/gex-lab/** (GitHub Pages, public repo
`MarcusChen1029/gex-lab`, which holds only the three page files). Anyone with the link
can view it; the data is read-only paper trading. After editing `web/`, publish with:

```
bash gex-lab/publish-page.sh "what changed"
```

## Run the page locally

```
python -m http.server 5180 --directory gex-lab/web
```
then open http://localhost:5180.

## Tests

```
node gex-lab/tests/test_gex.mts        # gamma, IV round trip, live BTC levels (Node 22+)
node gex-lab/tests/test_strategy.mts   # 16 bot-rule cases
```
