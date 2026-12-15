# GEX Lab: game-style interface (short design)

Approved by the owner on 2026-12-15.

## Intent
Make the GEX Lab page feel like a game. It should be clean and easy to read at a glance, with every feature kept. The owner chose a visual restyle (B) over game mechanics like players, levels and achievements (A), and said no pixel art.

## Goals
- A modern competitive-game menu/HUD look, in the style of Valorant or Apex.
- Who is winning, and what each market's regime is, readable in a glance.

## Non-goals
- No change to data, bots, charts' content or page structure. All tables and explanations stay.

## Anti-goals
- No pixel or arcade style.
- No noisy animation.
- No colour soup: red and green mean profit and loss only.

## Approaches considered
- **A. Game mechanics:** bots as players, levels, achievements. Not chosen by the owner.
- **B. Game look over the existing layout:** chosen.
- **B with pixel art:** ruled out by the owner.

## Design (as approved)
- **Base and type:**
  - Dark base with one bright accent (electric cyan); red and green only for P&L.
  - Cut-corner panels with thin borders and a faint glow on hover.
  - Condensed uppercase display type (Rajdhani-like) for headings.
  - Monospaced (tabular) numbers.
- **Scoreboard:**
  - Rank badges (#1, #2, ...).
  - An equity "health bar" per bot.
  - A two-sided bar for the edge versus the coin-flip control.
- **Market cards:**
  - A top stripe for the regime: cyan for long gamma, orange for short gamma.
  - A progress bar for where spot sits between the put wall and the call wall.
- **Status:** green, yellow and red status lights in the top bar and on Health.
- **Motion:** numbers count up on load and views fade in. Respect `prefers-reduced-motion`.

## Left to the builder
- Exact palette values, spacing and font choice. The font is served from Google Fonts, with a system fallback.
- Where else badges and bars fit without adding clutter.
- The light theme gets the same treatment in light colours.
