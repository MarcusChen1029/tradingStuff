// Paper bot runner, called by pg_cron every minute. Books in our own ledger, driven by the bots table (role):
//   strategy - one per variant (bots.variant), rules in _shared/strategy.ts
//   control  - one per strategy (bots.control_for): opens when its strategy opens (same symbol, same moment)
//              with a coin-flip direction, closes when it closes: isolates whether the strategy picks the
//              direction better than chance
//   hold     - equal-weight buy of every market on its first tradable quote, never sells
// Venue: every market is simulated as an OKX USDT-margined perpetual (symbols.okx_inst), 24/7, long or short.
// Fills: buys at the OKX ask, sells at the OKX bid, 0.05% taker fee per side. Funding is settled at each OKX
// funding time on every open position (longs pay a positive rate, shorts receive it), and once more on close.
// GEX levels are in the underlying's units; symbols.okx_ratio converts an OKX price into them (1 for most
// markets; GLD and SLV trade as XAU and XAG perpetuals). No orders are ever sent to a broker.
import { decide, RULES, type Lvl, type Pos, type Variant } from "../_shared/strategy.ts";
import { HORIZONS, SIGNAL_SPACING_MIN, scoreSignal, type SBar } from "../_shared/signals.ts";
import {
  admin, alpacaKeys, authorized, type Funding, json, logRun, okxBars, okxFunding, okxQuotes, type Quote, stockQuotes, usMarketOpen,
} from "../_shared/util.ts";

const OKX_FEE = 0.0005; // per side: OKX perpetual taker fee at the base tier
const QUOTE_MAX_AGE_MS = 10 * 60e3;
const BAR_BACKFILL_MS = 7 * 24 * 3600e3;
const FUNDING_CHECK_MIN = 5; // look for new funding settlements in the first minutes of each hour

/** A market whose OKX perpetual is not the underlying itself (GLD -> XAU), so levels need okx_ratio. */
const isProxy = (s: any) => !!s.okx_inst && !String(s.okx_inst).startsWith(`${s.symbol}-`);
/** Level units per OKX unit, or null while a proxy market has no measured ratio yet. */
const ratioOf = (s: any): number | null => (Number.isFinite(+s.okx_ratio) && +s.okx_ratio > 0 ? +s.okx_ratio : null);

/** Store OKX 5-minute candles for the charts and signal scores. Refetches from the last stored bar (it may have been partial). */
async function saveBars(sb: any, symbols: any[]): Promise<string> {
  let n = 0;
  const failed: string[] = [];
  for (const s of symbols.filter((x) => x.okx_inst)) { // one market at a time: OKX rate-limits candle requests
    try {
      const { data } = await sb.from("bars").select("ts").eq("symbol", s.symbol).order("ts", { ascending: false }).limit(1);
      const since = data?.[0]?.ts ? Date.parse(data[0].ts) : Date.now() - BAR_BACKFILL_MS;
      const rows = (await okxBars(s.okx_inst, since)).map((b) => ({ symbol: s.symbol, ...b }));
      for (let i = 0; i < rows.length; i += 1000) {
        const { error } = await sb.from("bars").upsert(rows.slice(i, i + 1000), { onConflict: "symbol,ts" });
        if (error) throw new Error(error.message);
      }
      n += rows.length;
    } catch (e) { failed.push(`${s.symbol} ${e instanceof Error ? e.message : e}`); }
  }
  return `bars ${n}${failed.length ? ` (failed: ${failed.join("; ")})` : ""}`;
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

    // ---- quotes: OKX for trading; Alpaca only for the proxy markets' price ratio and their pre-OKX positions ----
    const quotes: Record<string, Quote> = await okxQuotes();
    const proxies = symbols.filter(isProxy);
    let usOpen = false;
    let alp: Record<string, Quote> = {};
    const keys = alpacaKeys();
    if (keys) {
      usOpen = await usMarketOpen(keys);
      if (proxies.length) alp = await stockQuotes(proxies.map((s: any) => s.trade_symbol), keys);
    } else if (proxies.length) notes.push("no Alpaca keys: proxy price ratios not updated");
    const fresh = (q: Quote | undefined) => !!q && now - q.t <= QUOTE_MAX_AGE_MS;
    const midOf = (q: Quote) => (q.bid + q.ask) / 2;
    const ratioWrites: PromiseLike<unknown>[] = [];
    for (const s of proxies) {
      const a = alp[s.trade_symbol], o = quotes[s.okx_inst];
      if (usOpen && fresh(a) && fresh(o)) {
        s.okx_ratio = midOf(a) / midOf(o);
        ratioWrites.push(sb.from("symbols").update({ okx_ratio: s.okx_ratio }).eq("symbol", s.symbol));
      }
    }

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
    let opened = 0, closed = 0, settled = 0;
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

    // ---- funding ----
    const fundingCache = new Map<string, Promise<Funding[]>>();
    const fundingOf = (inst: string) => {
      if (!fundingCache.has(inst)) fundingCache.set(inst, okxFunding(inst));
      return fundingCache.get(inst)!;
    };
    /** Pay or receive every funding settlement since the position's last one, at the current mark. */
    async function settle(p: any, s: any, mark: number) {
      if (p.venue === "alpaca" && isProxy(s)) return; // closed at the Alpaca price instead
      const from = Math.max(Date.parse(p.funded_to ?? p.opened_at), Date.parse(p.opened_at));
      let paid = 0, last = from;
      for (const f of await fundingOf(s.okx_inst)) {
        if (f.t > from && f.t <= now) { paid += p.qty * mark * f.rate; last = Math.max(last, f.t); }
      }
      if (last === from) return;
      p.funding = (+p.funding || 0) + paid;
      p.funded_to = new Date(last).toISOString();
      cash[p.bot_id] -= paid;
      const { error } = await sb.from("positions").update({ funding: p.funding, funded_to: p.funded_to }).eq("bot_id", p.bot_id).eq("symbol", p.symbol);
      if (error) throw new Error(`funding ${p.bot_id} ${p.symbol}: ${error.message}`);
      settled++;
    }

    async function open(bot: string, s: any, dir: 1 | -1, q: Quote, mode: string, target: number | null, stop: number | null, reason: string) {
      const price = dir > 0 ? q.ask : q.bid;
      // Buy-and-hold spends its last slice on whatever cash is left, so fees on earlier buys never leave it a few
      // dollars short of the last market.
      const notional = bot === holdId && dir > 0 ? Math.min(alloc[bot], (cash[bot] - 0.01) / (1 + OKX_FEE)) : alloc[bot];
      const fee = notional * OKX_FEE;
      if (!(notional > 0)) { notes.push(`${bot} ${s.symbol}: no cash left`); return false; }
      if (dir > 0 && cash[bot] < notional + fee) { notes.push(`${bot} ${s.symbol}: not enough cash`); return false; }
      const qty = (dir * notional) / price;
      const at = new Date(now).toISOString();
      const p = { bot_id: bot, symbol: s.symbol, qty, avg_price: price, opened_at: at, mode, target, stop, venue: "okx", funding: 0, funded_to: at };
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

    /** Close at the OKX quote, or for a pre-OKX proxy position (GLD shares, say) at the Alpaca quote. */
    async function close(bot: string, s: any, q: Quote | null, reason: string) {
      const p = pos.get(posKey(bot, s.symbol));
      if (!p) return;
      const oldVenue = p.venue === "alpaca" && isProxy(s);
      let price: number, fee = 0, funding: number | null = null;
      if (oldVenue) {
        const a = alp[s.trade_symbol];
        price = a ? (p.qty > 0 ? a.bid : a.ask) : (lvlBy.get(s.symbol)?.spot ?? p.avg_price);
      } else {
        if (!q) return;
        price = p.qty > 0 ? q.bid : q.ask;
        try { await settle(p, s, midOf(q)); } catch (e) { notes.push(`${bot} ${s.symbol}: funding not settled (${e instanceof Error ? e.message : e})`); }
        fee = Math.abs(p.qty) * price * OKX_FEE;
        funding = +p.funding || 0; // already taken from cash as it was settled
      }
      const e1 = (await sb.from("positions").delete().eq("bot_id", bot).eq("symbol", s.symbol)).error;
      if (e1) throw new Error(`close ${bot} ${s.symbol}: ${e1.message}`);
      cash[bot] += p.qty * price - fee;
      const e2 = (await sb.from("trades").insert({
        bot_id: bot, symbol: s.symbol, side: p.qty > 0 ? "sell" : "buy", qty: Math.abs(p.qty), price, fee, funding,
        action: "close", reason, realized_pnl: p.qty * (price - p.avg_price) - fee - (funding ?? 0), ...snapshotCols(lvlBy.get(s.symbol)),
      })).error;
      if (e2) notes.push(`trade log ${bot} ${s.symbol}: ${e2.message}`);
      pos.delete(posKey(bot, s.symbol));
      closed++;
      bump(closedBy, bot);
    }

    // ---- decisions per market ----
    const fundingHour = new Date(now).getUTCMinutes() < FUNDING_CHECK_MIN;
    for (const s of symbols) {
      // Pre-OKX positions in a proxy market were in ETF units: close them first (strategy and control alike).
      if (isProxy(s)) {
        for (const b of bots) {
          if (pos.get(posKey(b.id, s.symbol))?.venue === "alpaca") await close(b.id, s, null, `moved to OKX: ${s.symbol} now trades as ${s.okx_inst}`);
        }
      }
      const q = s.okx_inst ? quotes[s.okx_inst] : undefined;
      if (!fresh(q)) continue;
      const mid = midOf(q!);
      if (fundingHour) {
        for (const b of bots) {
          const p = pos.get(posKey(b.id, s.symbol));
          if (!p) continue;
          try { await settle(p, s, mid); } catch (e) { notes.push(`funding ${s.symbol}: ${e instanceof Error ? e.message : e}`); break; }
        }
      }
      const k = ratioOf(s); // level units per OKX unit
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
        if (!sp && k == null) continue; // no ratio yet: no new trades in this market
        const kk = k ?? 1;
        // The rules work in level units; positions store OKX prices.
        const spos: Pos | null = sp
          ? { qty: sp.qty, avg_price: sp.avg_price * kk, opened_at: Date.parse(sp.opened_at), mode: sp.mode, target: sp.target == null ? null : sp.target * kk, stop: sp.stop == null ? null : sp.stop * kk }
          : null;
        const d = decide(S.variant as Variant, {
          lvl, prevSpot: prevSpot.get(s.symbol) ?? null, prevRegime, mid: mid * kk, pos: spos, canShort: s.can_short, now,
          lastExit: lastExit.get(posKey(S.id, s.symbol)) ?? null,
        });
        const cid = controlOf.get(S.id);
        const isGex = S.id === "gex"; // keeps the original reason text for the first pair
        if (d.kind === "open") {
          if (await open(S.id, s, d.dir, q!, d.mode, d.target / kk, d.stop / kk, d.reason) && cid) {
            // Control: same moment, coin-flip direction (long-only markets: long or sit out).
            const coin = Math.random() < 0.5;
            const cdir: 1 | -1 | 0 = coin ? 1 : (s.can_short ? -1 : 0);
            if (cdir !== 0 && !pos.has(posKey(cid, s.symbol))) {
              await open(cid, s, cdir, q!, "random", null, null, `coin flip (${cdir > 0 ? "long" : "short"}) alongside ${isGex ? "GEX" : S.name} ${d.dir > 0 ? "long" : "short"}`);
            }
          }
        } else if (d.kind === "close") {
          await close(S.id, s, q!, d.reason);
          if (cid) await close(cid, s, q!, `${isGex ? "GEX bot" : S.name} closed (${d.reason})`);
        }
      }

      if (holdId && !pos.has(posKey(holdId, s.symbol))) await open(holdId, s, 1, q!, "hold", null, null, "initial equal-weight buy");
    }

    // ---- persist cash + equity ----
    // Equity curve: one point every 5 minutes, plus one right after any trade (keeps the table small).
    const saveEquity = opened + closed > 0 || new Date(now).getUTCMinutes() % 5 === 2;
    const cashWrites: PromiseLike<unknown>[] = [...ratioWrites];
    for (const b of bots) {
      let value = 0, n = 0;
      for (const p of pos.values()) {
        if (p.bot_id !== b.id) continue;
        const s = symbols.find((x: any) => x.symbol === p.symbol);
        const q = s?.okx_inst ? quotes[s.okx_inst] : undefined;
        value += p.qty * (q ? midOf(q) : p.avg_price);
        n++;
      }
      cashWrites.push(sb.from("bots").update({ cash: cash[b.id] }).eq("id", b.id));
      if (saveEquity) await sb.from("equity_snapshots").insert({ bot_id: b.id, cash: cash[b.id], positions_value: value, equity: cash[b.id] + value, open_positions: n });
    }

    await Promise.all(cashWrites);

    // ---- signal log: every moment a variant would trade, on both level sets (never blocks trading) ----
    // Entry, target and stop are stored in OKX prices, like the trades, and scored on OKX candles.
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
        const q = s.okx_inst ? quotes[s.okx_inst] : undefined;
        const k = ratioOf(s);
        if (!fresh(q) || k == null) continue;
        const mid = midOf(q!);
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
            const d = decide(v, { lvl, prevSpot: prevSpot.get(s.symbol) ?? null, prevRegime, mid: mid * k, pos: null, canShort: s.can_short, now, lastExit: null });
            if (d.kind !== "open") continue;
            seen.add(key);
            queue.push({
              ts: new Date(now).toISOString(), symbol: s.symbol, variant: v, levels, dir: d.dir, mode: d.mode, entry: mid,
              target: d.target / k, stop: d.stop / k, em: lvl!.expected_move == null ? null : lvl!.expected_move / k,
              regime: lvl!.regime, reason: d.reason, level_ts: new Date(lvl!.ts).toISOString(),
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
    try { notes.push(await saveBars(sb, symbols)); }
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

    const msg = `opened ${opened}${opened ? ` (${tally(openedBy)})` : ""}, closed ${closed}${closed ? ` (${tally(closedBy)})` : ""}` +
      `${settled ? `, funding ${settled}` : ""}, US ${usOpen ? "open" : "closed"}${notes.length ? "; " + notes.join("; ") : ""}`;
    await logRun(sb, "bot", null, true, msg, t0);
    return json({ ok: true, opened, closed, settled, usOpen, notes });
  } catch (e) {
    const msg = e instanceof Error ? e.message : String(e);
    await logRun(sb, "bot", null, false, msg, t0);
    return json({ ok: false, error: msg }, 500);
  }
});
