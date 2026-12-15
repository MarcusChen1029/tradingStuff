# GEX Lab game-style UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restyle the GEX Lab page as a modern competitive-game HUD. Add rank badges, health and edge bars, regime stripes, status lights and light motion, without changing data or structure.

**Architecture:** Most of the change is a new token set and component rules in `web/style.css`. `web/app.js` gets three pure helpers (tested), plus the extra markup that uses them. Chart colours move from hard-coded hex to the new palette in `colors()`.

**Tech Stack:** Static HTML/CSS/JS, lightweight-charts 4.2.3, Google Fonts (Rajdhani for display, Inter for text, JetBrains Mono for numbers).

**Spec:** `docs/superpowers/specs/2026-12-15-gex-lab-game-ui-design.md`

## Global Constraints
- No pixel or arcade styling.
- One accent: cyan `#22e1ff`, plus orange `#ff8a3d` for short gamma only.
- Red and green mean P&L only: profit green `#2ee59d`, loss red `#ff4d6d`.
- Every existing table, fold, chart and text stays.
- Motion is off under `prefers-reduced-motion: reduce`.
- The light theme keeps working.

## Review Focus
- A market with no put wall, no call wall, or call ≤ put → the range meter is hidden, never NaN.
- Every bot with a 0 return, or a missing control → the edge bar has width 0 and no division by zero.
- A refresh every 60 s → count-up must not replay on refresh, only on view entry.
- Dark/light toggle → chart colours follow the theme on the next render.
- Narrow phone (375 px) → scoreboard scrolls sideways and nothing overlaps.

---

### Task 1: Pure UI helpers + test

**Files:** Modify `web/app.js` (near `signedPp`). Test: `tests/test_page_ui.mjs`.

**Produces:**
- `wallPos(lv) -> number|null`: (spot − put_wall) / (call_wall − put_wall), clamped to [0, 1]. Returns null unless both walls are numbers and call > put.
- `edgeFrac(v, maxAbs) -> number`: |v| / maxAbs clamped to [0, 1]. Returns 0 if either is not finite or maxAbs ≤ 0.
- `rankOrder(list, key) -> Map<id, rank>`: 1-based rank by key, descending. Non-finite values go last.

- [ ] Test (regex-extract like test_page_signals.mjs):
  - `wallPos({spot:105,put_wall:100,call_wall:110})===0.5`
  - clamps 120 → 1 and 90 → 0
  - `wallPos({spot:1,put_wall:null,call_wall:5})===null`
  - `wallPos` with call==put → null
  - `edgeFrac(0.02,0.04)===0.5`
  - `edgeFrac(0.1,0.04)===1`
  - `edgeFrac(NaN,1)===0` and `edgeFrac(1,0)===0`
  - `rankOrder([{id:'a',r:1},{id:'b',r:3},{id:'c',r:NaN}],'r')` gives b→1, a→2, c→3
- [ ] Run `node tests/test_page_ui.mjs`; it should FAIL (helpers missing). Implement, re-run, PASS. Commit.

### Task 2: Theme, type, panels, HUD top bar

**Files:** `web/style.css` (rewrite tokens and components), `web/index.html` (font link, status light span in the header), `web/app.js` `colors()` + chart `fontFamily`.

- [ ] Dark is the default. Tokens: `--bg #0a0e14`, `--panel #111824`, `--line #1f2a3a`, `--ink #e8f0fa`, `--grey #7d8ba1`, `--accent #22e1ff`, `--short #ff8a3d`, `--up #2ee59d`, `--down #ff4d6d`. Light theme uses matching light values.
- [ ] Panels get cut corners: `clip-path: polygon(...)` with a 10px chamfer at top-right and bottom-left. Hover glow: `box-shadow: 0 0 0 1px var(--accent), 0 0 18px color-mix(in srgb,var(--accent) 25%,transparent)`.
- [ ] Headings are Rajdhani 700 uppercase with letter-spacing 0.04em; numbers use `JetBrains Mono` tabular. `.neg` → `--down`, `.pos` → `--up`.
- [ ] `colors()` returns the new palette per theme, incl. `up` and `down` used by candles and trade boxes.
- [ ] Verify: `node --check web/app.js`, then load it in the local preview with no console errors. Commit.

### Task 3: Scoreboard game elements

**Files:** `web/app.js` (`viewOverview` leaderboard, `viewBots` row), `web/style.css`.

- [ ] **Rank badge:** strategy rows get `<span class="rank r{n}">#n</span>`, ranked by `rankOrder(strategies, 'ret')`. #1, #2 and #3 get gold, silver and bronze edges. Controls and hold get no badge.
- [ ] **Health bar:** `<span class="hp"><i style="width:X%"></i></span>` under the equity, with X = equity / start_cash × 50%, clamped to 0–100. So 50% = break-even, and the fill is coloured `--up` above start and `--down` below.
- [ ] **Edge bar:** in the vs-control cell, `<span class="edge"><i class="l|r" style="width:Y%"></i></span>` with Y = `edgeFrac(vs, maxAbs over strategies)` × 50%. It is centred, grows right in `--up` when ahead and left in `--down` when behind.
- [ ] Verify in the preview on #overview and #bots. Commit.

### Task 4: Market cards and status lights

**Files:** `web/app.js` (overview `card`, `viewHealth`, header light), `web/style.css`.

- [ ] Card gets class `rg-long` or `rg-short`, which gives a 3px top stripe (accent or `--short`). The regime badge uses the same colours.
- [ ] A range meter under the spot shows a thin bar from put wall to call wall with a dot at `wallPos(lv)`. It is hidden when null.
- [ ] Status lights:
  - `.light.ok`, `.light.warn` and `.light.bad` are 8px dots, with a pulse animation on ok.
  - Health table rows use them in place of the `okmark` and `badmark` squares.
  - The header light `#hud-light` turns bad if the latest bot run failed or is older than 5 min, warn if any symbol is stale, otherwise ok. The check runs on every refresh, from the latest bot run.
- [ ] Verify the overview cards and #health in the preview. Commit.

### Task 5: Motion

**Files:** `web/app.js` (render hook), `web/style.css`.

- [ ] `.view-in` fade/slide (180 ms) on route change only.
- [ ] `countUp(root)` animates elements with `data-count` (number) and `data-fmt` ('usd'|'pct') over 600 ms. It runs only when the route changed, not on the 60 s refresh, and is skipped under reduced motion.
- [ ] Verify by switching views in the preview; check the refresh does not re-animate. Commit.

### Task 6: Ship

- [ ] Run all tests (`node tests/test_page_signals.mjs`, `node tests/test_page_ui.mjs`, the .mts suites) and `node --check web/app.js`.
- [ ] Take screenshots of overview, bots, market, signals and health in dark and light, plus overview at 375 px.
- [ ] Publish, verify live, open the PR and merge.
