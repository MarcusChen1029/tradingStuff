// Paper bot runner, called by pg_cron every minute. Books in our own ledger, driven by the bots table (role):
//   strategy - one per variant (bots.variant), rules in _shared/strategy.ts
//   control  - one per strategy (bots.control_for): opens when its strategy opens (same symbol, same moment)
//              with a coin-flip direction, closes when it closes: isolates whether the strategy picks the
//              direction better than chance
//   hold     - equal-weight buy of every market on its first tradable quote, never sells
// Fills: buys at the ask, sells at the bid. Crypto pays a 0.25% fee per side; US shares 0.
// Crypto shorts are simulated perpetual-futures shorts (Alpaca spot cannot short): 0.05% per side, priced off the
// same spot quotes, plus the Deribit perpetual's funding over the hold, settled when the position closes.
// No orders are ever sent to a broker.
import { decide, RULES, type Lvl, type Pos, type Variant } from "../_shared/strategy.ts";
import { HORIZONS, SIGNAL_SPACING_MIN, scoreSignal, type SBar } from "../_shared/signals.ts";
import {
  admin, alpacaKeys, authorized, type Bar, cryptoBars, cryptoQuotes, deribitFunding, json, logRun, type Quote, stockBars, stockQuotes, usMarketOpen,
} from "../_shared/util.ts";

const CRYPTO_FEE = 0.0025;
const PERP_FEE = 0.0005; // per side, simulated crypto perpetual shorts (Deribit taker fee)
const QUOTE_MAX_AGE_MS = 10 * 60e3;
const BAR_BACKFILL_MS = 7 * 24 * 3600e3;

/** Store 5-minute candles for the charts. Refetches from the last stored bar (it may have been partial). */
async function saveBars(sb: any, symbols: any[], keys: ReturnType<typeof alpacaKeys>): Promise<string> {
  const since = async (sym: string) => {
    const { data } = await sb.from("bars").select("ts").eq("symbol", sym).order("ts", { ascending: false }).limit(1);
    return data?.[0]?.ts ?? new Date(Date.now() - BAR_BACKFILL_MS).toISOString();
  };
  const groups = [
    { list: symbols.filter((s) => s.asset_class === "crypto"), fetch: (t: string[], st: string) => cryptoBars(t, st) },
    ...(keys ? [{ list: symbols.filter((s) => s.asset_class !== "crypto"), fetch: (t: string[], st: string) => stockBars(t, st, keys) }] : []),
  ];
  let n = 0;
  for (const g of groups) {
    if (!g.list.length) continue;
    const starts = await Promise.all(g.list.map((s) => since(s.symbol)));
    const start = starts.sort()[0]; // earliest; upsert makes overlap harmless
    const got: Record<string, Bar[]> = await g.fetch(g.list.map((s) => s.trade_symbol), start);
    const rows = g.list.flatMap((s) => (got[s.trade_symbol] ?? []).map((b) => ({ symbol: s.symbol, ...b })));
    for (let i = 0; i < rows.length; i += 1000) {
      const { error } = await sb.from("bars").upsert(rows.slice(i, i + 1000), { onConflict: "symbol,ts" });
      if (error) throw new Error(`bars upsert: ${error.message}`);
    }
    n += rows.length;
  }
  return `bars ${n}`;
}

Deno.serve(async (req) => {
  const t0 = Date.now();
  const sb = admin();
  if (!(await authorized(req, sb))) return json({ error: "unauthorized" }, 401);
  const now = Date.now();
  const notes: string[] = [];

  try {
    const [{ data: symbols }, { data: bots }, { data: positions }, { data: latest }, { data: older }, { data: closes }] =
      await Promise.all([
        sb.from("symbols").select("*").eq("active", true).order("sort"),
        sb.from("bots").select("*"),
        sb.from("positions").select("*"),
        sb.from("latest_levels").select("*"),
        sb.from("level_snapshots").select("symbol, ts, spot, regime")
          .gte("ts", new Date(now - 80 * 60e3).toISOString())
          .order("ts", { ascending: false }),
        sb.from("trades").select("bot_id, symbol, ts").eq("action", "close")
          .gte("ts", new Date(now - 3 * 3600e3).toISOString()),
      ]);
    if (!symbols || !bots || !positions || !latest) throw new Error("load failed");

    // ---- quotes ----
    const crypto = symbols.filter((s: any) => s.asset_class === "crypto");
    const us = symbols.filter((s: any) => s.asset_class !== "crypto");
    const quotes: Record<string, Quote> = await cryptoQuotes(crypto.map((s: any) => s.trade_symbol));
    let usOpen = false;
    const keys = alpacaKeys();
    if (keys) {
      usOpen = await usMarketOpen(keys);
      Object.assign(quotes, await stockQuotes(us.map((s: any) => s.trade_symbol), keys)); // also used to mark positions when closed
    } else notes.push("no Alpaca keys: US markets idle");

    // ---- state ----
    const cash: Record<string, number> = Object.fromEntries(bots.map((b: any) => [b.id, b.cash]));
    const alloc: Record<string, number> = Object.fromEntries(bots.map((b: any) => [b.id, b.start_cash / symbols.length]));
    const posKey = (b: string, s: string) => `${b}|${s}`;
    const pos = new Map<string, any>(positions.map((p: any) => [posKey(p.bot_id, p.symbol), p]));
    const lvlBy = new Map<string, any>(latest.map((l: any) => [l.symbol, l]));
    const prevSpot = new Map<string, number>(); // newest snapshot between 80 and 45 min ago
    const recent = new Map<string, any[]>(); // per symbol, newest first, for prevRegime
    for (const o of older ?? []) {
      if (Date.parse(o.ts) <= now - 45 * 60e3 && !prevSpot.has(o.symbol)) prevSpot.set(o.symbol, o.spot);
      if (!recent.has(o.symbol)) recent.set(o.symbol, []);
      recent.get(o.symbol)!.push(o);
    }
    const lastExit = new Map<string, number>();
    for (const c of closes ?? []) {
      const k = posKey(c.bot_id, c.symbol), t = Date.parse(c.ts);
      if (!lastExit.has(k) || t > lastExit.get(k)!) lastExit.set(k, t);
    }
    let opened = 0, closed = 0;
    const strategies = bots.filter((b: any) => b.role === "strategy");
    const controlOf = new Map<string, string>(bots.filter((b: any) => b.role === "control").map((b: any) => [b.control_for, b.id]));
    const holdId: string | undefined = bots.find((b: any) => b.role === "hold")?.id;
    const label = (id: string) => {
      const b = bots.find((x: any) => x.id === id);
      return b?.role === "strategy" ? b.variant : b?.role === "control" ? "ctl" : "hold";
    };
    const openedBy: Record<string, number> = {}, closedBy: Record<string, number> = {};
    const bump = (m: Record<string, number>, id: string) => { const k = label(id); m[k] = (m[k] ?? 0) + 1; };
    const tally = (m: Record<string, number>) => Object.entries(m).map(([k, n]) => `${k} ${n}`).join(", ");

    const snapshotCols = (l: any) => l
      ? { regime: l.regime, spot: l.spot, gamma_flip: l.gamma_flip, call_wall: l.call_wall, put_wall: l.put_wall }
      : {};

    async function open(bot: string, s: any, dir: 1 | -1, q: Quote, mode: string, target: number | null, stop: number | null, reason: string) {
      const price = dir > 0 ? q.ask : q.bid;
      // Buy-and-hold spends its last slice on whatever cash is left: the crypto fees on earlier buys
      // would otherwise leave it a few dollars short of the 15th market forever.
      const rate = s.asset_class === "crypto" ? (dir < 0 ? PERP_FEE : CRYPTO_FEE) : 0;
      const notional = bot === holdId && dir > 0 ? Math.min(alloc[bot], (cash[bot] - 0.01) / (1 + rate)) : alloc[bot];
      const fee = notional * rate;
      if (!(notional > 0)) { notes.push(`${bot} ${s.symbol}: no cash left`); return false; }
      if (dir > 0 && cash[bot] < notional + fee) { notes.push(`${bot} ${s.symbol}: not enough cash`); return false; }
      const qty = (dir * notional) / price;
      const p = { bot_id: bot, symbol: s.symbol, qty, avg_price: price, opened_at: new Date().toISOString(), mode, target, stop };
      const e1 = (await sb.from("positions").insert(p)).error;
      if (e1) throw new Error(`open ${bot} ${s.symbol}: ${e1.message}`);
      cash[bot] -= qty * price + fee;
      const e2 = (await sb.from("trades").insert({
        bot_id: bot, symbol: s.symbol, side: dir > 0 ? "buy" : "sell", qty: Math.abs(qty), price, fee,
        action: "open", reason, target, stop, ...snapshotCols(lvlBy.get(s.symbol)),
      })).error;
      if (e2) throw new Error(`trade ${bot} ${s.symbol}: ${e2.message}`);
      pos.set(posKey(bot, s.symbol), p);
      opened++;
      bump(openedBy, bot);
      return true;
    }

    async function close(bot: string, s: any, q: Quote, reason: string) {
      const p = pos.get(posKey(bot, s.symbol));
      if (!p) return;
      const price = p.qty > 0 ? q.bid : q.ask;
      const perp = s.asset_class === "crypto" && p.qty < 0;
      const fee = s.asset_class === "crypto" ? Math.abs(p.qty) * price * (perp ? PERP_FEE : CRYPTO_FEE) : 0;
      // Funding as a cost to us: a positive rate means longs pay shorts, so the short receives it.
      let funding: number | null = null;
      if (perp) {
        try {
          funding = -Math.abs(p.qty) * price * (await deribitFunding(`${s.symbol}-PERPETUAL`, Date.parse(p.opened_at), Date.now()));
        } catch (e) { notes.push(`${bot} ${s.symbol}: funding unknown (${(e as Error).message})`); }
      }
      const e1 = (await sb.from("positions").delete().eq("bot_id", bot).eq("symbol", s.symbol)).error;
      if (e1) throw new Error(`close ${bot} ${s.symbol}: ${e1.message}`);
      cash[bot] += p.qty * price - fee - (funding ?? 0);
      await sb.from("trades").insert({
        bot_id: bot, symbol: s.symbol, side: p.qty > 0 ? "sell" : "buy", qty: Math.abs(p.qty), price, fee, funding,
        action: "close", reason, realized_pnl: p.qty * (price - p.avg_price) - fee - (funding ?? 0), ...snapshotCols(lvlBy.get(s.symbol)),
      });
      pos.delete(posKey(bot, s.symbol));
      closed++;
      bump(closedBy, bot);
    }

    // ---- decisions per market ----
    for (const s of symbols) {
      const q = quotes[s.trade_symbol];
      const tradable = !!q && now - q.t <= QUOTE_MAX_AGE_MS && (s.asset_class === "crypto" || usOpen);
      if (!tradable) continue;
      const mid = (q.bid + q.ask) / 2;
      const l = lvlBy.get(s.symbol);
      const lvl: Lvl | null = l
        ? { ts: Date.parse(l.ts), spot: l.spot, regime: l.regime, gamma_flip: l.gamma_flip, call_wall: l.call_wall, put_wall: l.put_wall, expected_move: l.expected_move }
        : null;
      const prevRegime = (recent.get(s.symbol) ?? []).find((o) => {
        const t = Date.parse(o.ts);
        return lvl != null && t < lvl.ts && t >= lvl.ts - RULES.levelMaxAgeMin * 60e3;
      })?.regime ?? null;

      for (const S of strategies) {
        const sp = pos.get(posKey(S.id, s.symbol));
        const spos: Pos | null = sp
          ? { qty: sp.qty, avg_price: sp.avg_price, opened_at: Date.parse(sp.opened_at), mode: sp.mode, target: sp.target, stop: sp.stop }
          : null;
        const d = decide(S.variant as Variant, {
          lvl, prevSpot: prevSpot.get(s.symbol) ?? null, prevRegime, mid, pos: spos, canShort: s.can_short, now,
          lastExit: lastExit.get(posKey(S.id, s.symbol)) ?? null,
        });
        const cid = controlOf.get(S.id);
        const isGex = S.id === "gex"; // keeps the original reason text for the first pair
        if (d.kind === "open") {
          if (await open(S.id, s, d.dir, q, d.mode, d.target, d.stop, d.reason) && cid) {
            // Control: same moment, coin-flip direction (long-only markets: long or sit out).
            const coin = Math.random() < 0.5;
            const cdir: 1 | -1 | 0 = coin ? 1 : (s.can_short ? -1 : 0);
            if (cdir !== 0 && !pos.has(posKey(cid, s.symbol))) {
              await open(cid, s, cdir, q, "random", null, null, `coin flip (${cdir > 0 ? "long" : "short"}) alongside ${isGex ? "GEX" : S.name} ${d.dir > 0 ? "long" : "short"}`);
            }
          }
        } else if (d.kind === "close") {
          await close(S.id, s, q, d.reason);
          if (cid) await close(cid, s, q, `${isGex ? "GEX bot" : S.name} closed (${d.reason})`);
        }
      }

      if (holdId && !pos.has(posKey(holdId, s.symbol))) await open(holdId, s, 1, q, "hold", null, null, "initial equal-weight buy");
    }

    // ---- persist cash + equity ----
    // Equity curve: one point every 5 minutes, plus one right after any trade (keeps the table small).
    const saveEquity = opened + closed > 0 || new Date(now).getUTCMinutes() % 5 === 2;
    const cashWrites: PromiseLike<unknown>[] = [];
    for (const b of bots) {
      let value = 0, n = 0;
      for (const p of pos.values()) {
        if (p.bot_id !== b.id) continue;
        const s = symbols.find((x: any) => x.symbol === p.symbol);
        const q = s ? quotes[s.trade_symbol] : undefined;
        const mark = q ? (q.bid + q.ask) / 2 : (lvlBy.get(p.symbol)?.spot ?? p.avg_price);
        value += p.qty * mark;
        n++;
      }
      cashWrites.push(sb.from("bots").update({ cash: cash[b.id] }).eq("id", b.id));
      if (saveEquity) await sb.from("equity_snapshots").insert({ bot_id: b.id, cash: cash[b.id], positions_value: value, equity: cash[b.id] + value, open_positions: n });
    }

    await Promise.all(cashWrites);

    // ---- signal log: every moment a variant would trade, on both level sets (never blocks trading) ----
    try {
      const toLvl = (l: any): Lvl => ({ ts: Date.parse(l.ts), spot: l.spot, regime: l.regime, gamma_flip: l.gamma_flip, call_wall: l.call_wall, put_wall: l.put_wall, expected_move: l.expected_move });
      const [{ data: nearRows, error: e1 }, { data: sigRecent, error: e2 }] = await Promise.all([
        sb.from("near_levels").select("symbol, ts, spot, regime, gamma_flip, call_wall, put_wall, expected_move")
          .gte("ts", new Date(now - 80 * 60e3).toISOString()).order("ts", { ascending: false }),
        sb.from("signals").select("variant, levels, symbol")
          .gte("ts", new Date(now - SIGNAL_SPACING_MIN * 60e3).toISOString()),
      ]);
      if (e1 || e2) throw new Error((e1 ?? e2)!.message);
      const nearBy = new Map<string, any[]>(); // newest first
      for (const r of nearRows ?? []) {
        if (!nearBy.has(r.symbol)) nearBy.set(r.symbol, []);
        nearBy.get(r.symbol)!.push(r);
      }
      const seen = new Set<string>((sigRecent ?? []).map((r: any) => `${r.variant}|${r.levels}|${r.symbol}`));
      const variants = [...new Set(strategies.map((b: any) => b.variant as Variant))];
      const queue: any[] = [];
      for (const s of symbols) {
        const q = quotes[s.trade_symbol];
        if (!(!!q && now - q.t <= QUOTE_MAX_AGE_MS && (s.asset_class === "crypto" || usOpen))) continue;
        const mid = (q.bid + q.ask) / 2;
        const rows = nearBy.get(s.symbol) ?? [];
        const sets: [string, any | null, any[]][] = [
          ["all", lvlBy.get(s.symbol) ?? null, recent.get(s.symbol) ?? []],
          ["near30", rows[0] ?? null, rows.slice(1)],
        ];
        for (const [levels, row, hist] of sets) {
          const lvl = row ? toLvl(row) : null;
          const prevRegime = lvl ? hist.find((o) => { const t = Date.parse(o.ts); return t < lvl.ts && t >= lvl.ts - RULES.levelMaxAgeMin * 60e3; })?.regime ?? null : null;
          for (const v of variants) {
            const key = `${v}|${levels}|${s.symbol}`;
            if (seen.has(key)) continue;
            const d = decide(v, { lvl, prevSpot: prevSpot.get(s.symbol) ?? null, prevRegime, mid, pos: null, canShort: s.can_short, now, lastExit: null });
            if (d.kind !== "open") continue;
            seen.add(key);
            queue.push({
              ts: new Date(now).toISOString(), symbol: s.symbol, variant: v, levels, dir: d.dir, mode: d.mode, entry: mid,
              target: d.target, stop: d.stop, em: lvl!.expected_move, regime: lvl!.regime, reason: d.reason, level_ts: new Date(lvl!.ts).toISOString(),
            });
          }
        }
      }
      if (queue.length) {
        const { error } = await sb.from("signals").insert(queue);
        if (error) throw new Error(error.message);
        notes.push(`signals +${queue.length}`);
      }
    } catch (e) { notes.push(`signal log failed: ${e instanceof Error ? e.message : e}`); }

    // ---- candles for the charts (never blocks trading) ----
    try { notes.push(await saveBars(sb, symbols, keys)); }
    catch (e) { notes.push(`bars failed: ${e instanceof Error ? e.message : e}`); }

    // ---- score open signals against the stored candles (never blocks trading) ----
    try {
      const { data: todo, error } = await sb.from("signals").select("*").is("scored_at", null).order("ts", { ascending: true }).limit(200);
      if (error) throw new Error(error.message);
      const bySym = new Map<string, any[]>();
      for (const g of todo ?? []) {
        if (!bySym.has(g.symbol)) bySym.set(g.symbol, []);
        bySym.get(g.symbol)!.push(g);
      }
      let scored = 0;
      for (const [sym, sigs] of bySym) {
        const t = sigs.map((g) => Date.parse(g.ts));
        const from = new Date(Math.min(...t) - 5 * 60e3).toISOString();
        const to = new Date(Math.max(...t) + (HORIZONS.ret_4h + 5) * 60e3).toISOString();
        const bars: SBar[] = [];
        // PostgREST caps a request at 1000 rows without an error, so page until a short page.
        for (let i = 0; ; i += 1000) {
          const { data, error: be } = await sb.from("bars").select("ts, o, h, l, c").eq("symbol", sym)
            .gte("ts", from).lte("ts", to).order("ts", { ascending: true }).range(i, i + 999);
          if (be) throw new Error(`bars: ${be.message}`);
          for (const b of data ?? []) bars.push({ ts: Date.parse(b.ts), o: +b.o, h: +b.h, l: +b.l, c: +b.c });
          if ((data?.length ?? 0) < 1000) break;
        }
        for (const g of sigs) {
          const { scored_at, ...cols } = scoreSignal({ ...g, ts: Date.parse(g.ts) }, bars, now);
          if (!Object.keys(cols).length && scored_at == null) continue;
          const { error: ue } = await sb.from("signals").update({ ...cols, ...(scored_at != null ? { scored_at: new Date(scored_at).toISOString() } : {}) }).eq("id", g.id);
          if (ue) throw new Error(`signal update: ${ue.message}`);
          if (scored_at != null) scored++;
        }
      }
      if (scored) notes.push(`scored ${scored}`);
    } catch (e) { notes.push(`score failed: ${e instanceof Error ? e.message : e}`); }

    const msg = `opened ${opened}${opened ? ` (${tally(openedBy)})` : ""}, closed ${closed}${closed ? ` (${tally(closedBy)})` : ""}, US ${usOpen ? "open" : "closed"}${notes.length ? "; " + notes.join("; ") : ""}`;
    await logRun(sb, "bot", null, true, msg, t0);
    return json({ ok: true, opened, closed, usOpen, notes });
  } catch (e) {
    const msg = e instanceof Error ? e.message : String(e);
    await logRun(sb, "bot", null, false, msg, t0);
    return json({ ok: false, error: msg }, 500);
  }
});
