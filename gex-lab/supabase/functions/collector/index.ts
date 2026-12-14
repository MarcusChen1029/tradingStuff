// Collector: pulls one market's option chain, computes GEX levels, stores them.
// Called by pg_cron every 15 min: POST /collector?symbol=SPY  (header x-cron-secret).
// ?force=1 collects US symbols even when the market is closed (testing only).
import { computeLevels, impliedVol, nearExpiry, yearsTo, type Contract } from "../_shared/gex.ts";
import { admin, ALPACA_DATA, ALPACA_PAPER, alpacaGet, alpacaKeys, authorized, json, logRun, usMarketOpen } from "../_shared/util.ts";

const DAY = 864e5;
const MON: Record<string, number> = { JAN: 0, FEB: 1, MAR: 2, APR: 3, MAY: 4, JUN: 5, JUL: 6, AUG: 7, SEP: 8, OCT: 9, NOV: 10, DEC: 11 };

interface Chain { spot: number; contracts: Contract[]; raw: unknown; r: number; band: number; source: string }

async function deribitChain(currency: string): Promise<Chain> {
  const base = "https://www.deribit.com/api/v2/public";
  const [book, idx] = await Promise.all([
    fetch(`${base}/get_book_summary_by_currency?currency=${currency}&kind=option`).then((r) => r.json()),
    fetch(`${base}/get_index_price?index_name=${currency.toLowerCase()}_usd`).then((r) => r.json()),
  ]);
  const spot = idx?.result?.index_price;
  if (!(spot > 0) || !Array.isArray(book?.result)) throw new Error("deribit: bad response");
  const now = Date.now();
  const contracts: Contract[] = [];
  for (const b of book.result) {
    const [, d, k, t] = String(b.instrument_name).split("-");
    const m = /^(\d{1,2})([A-Z]{3})(\d{2})$/.exec(d ?? "");
    if (!m || (t !== "C" && t !== "P")) continue;
    const expiry = Date.UTC(2000 + +m[3], MON[m[2]], +m[1], 8); // Deribit expires 08:00 UTC
    if (expiry - now > 90 * DAY) continue;
    contracts.push({ strike: +k, type: t, expiry, oi: +b.open_interest || 0, iv: (+b.mark_iv || 0) / 100, mult: 1 });
  }
  const raw = book.result.map((b: any) => [b.instrument_name, b.open_interest, b.mark_iv, b.bid_price, b.ask_price, b.underlying_price, b.volume]);
  return { spot, contracts, raw: { spot, cols: ["instrument", "oi", "mark_iv", "bid_btc", "ask_btc", "underlying", "volume"], rows: raw }, r: 0, band: 0.2, source: "deribit" };
}

async function alpacaChain(symbol: string): Promise<Chain> {
  const keys = alpacaKeys();
  if (!keys) throw new Error("ALPACA_KEY_ID / ALPACA_SECRET_KEY not set");
  const now = Date.now();
  const today = new Date(now).toISOString().slice(0, 10);
  const until = new Date(now + 45 * DAY).toISOString().slice(0, 10);

  const snap = await alpacaGet(`${ALPACA_DATA}/v2/stocks/${symbol}/snapshot?feed=iex`, keys);
  const q = snap.latestQuote ?? {};
  const spot = q.bp > 0 && q.ap > 0 ? (q.bp + q.ap) / 2 : (snap.latestTrade?.p ?? snap.dailyBar?.c);
  if (!(spot > 0)) throw new Error("no spot price");

  // Open interest (updated overnight) from the contract list.
  const oi = new Map<string, { type: "C" | "P"; strike: number; expiry: number; oi: number }>();
  let token = "";
  for (let page = 0; page < 20; page++) {
    const d = await alpacaGet(
      `${ALPACA_PAPER}/v2/options/contracts?underlying_symbols=${symbol}&status=active&expiration_date_gte=${today}` +
        `&expiration_date_lte=${until}&limit=10000${token ? `&page_token=${token}` : ""}`, keys);
    for (const c of d.option_contracts ?? []) {
      const n = Number(c.open_interest);
      if (!(n > 0)) continue;
      oi.set(c.symbol, {
        type: c.type === "call" ? "C" : "P",
        strike: Number(c.strike_price),
        expiry: Date.parse(`${c.expiration_date}T21:00:00Z`), // ~16:00 New York
        oi: n,
      });
    }
    token = d.next_page_token ?? "";
    if (!token) break;
  }

  // Implied vols + quotes from option snapshots.
  const snaps: Record<string, any> = {};
  token = "";
  for (let page = 0; page < 30; page++) {
    const d = await alpacaGet(
      `${ALPACA_DATA}/v1beta1/options/snapshots/${symbol}?feed=indicative&limit=1000&expiration_date_lte=${until}` +
        `${token ? `&page_token=${token}` : ""}`, keys);
    Object.assign(snaps, d.snapshots ?? {});
    token = d.next_page_token ?? "";
    if (!token) break;
  }

  const r = 0.04;
  const contracts: Contract[] = [];
  const raw: unknown[] = [];
  for (const [occ, c] of oi) {
    const s = snaps[occ];
    const bid = s?.latestQuote?.bp, ask = s?.latestQuote?.ap;
    let iv = Number(s?.impliedVolatility);
    if (!(iv > 0) && bid > 0 && ask >= bid) iv = impliedVol((bid + ask) / 2, spot, c.strike, yearsTo(c.expiry, now), r, c.type);
    raw.push([occ, c.oi, Number.isFinite(iv) ? +iv.toFixed(4) : null, bid ?? null, ask ?? null]);
    if (iv > 0) contracts.push({ ...c, iv, mult: 100 });
  }
  return { spot, contracts, raw: { spot, cols: ["occ", "oi", "iv", "bid", "ask"], rows: raw }, r, band: 0.15, source: "alpaca" };
}

async function gzip(obj: unknown): Promise<Uint8Array> {
  const stream = new Blob([JSON.stringify(obj)]).stream().pipeThrough(new CompressionStream("gzip"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

Deno.serve(async (req) => {
  const t0 = Date.now();
  const sb = admin();
  if (!(await authorized(req, sb))) return json({ error: "unauthorized" }, 401);
  const url = new URL(req.url);
  const symbol = url.searchParams.get("symbol") ?? "";
  const force = url.searchParams.get("force") === "1";

  const { data: sym } = await sb.from("symbols").select("*").eq("symbol", symbol).maybeSingle();
  if (!sym) return json({ error: `unknown symbol ${symbol}` }, 400);

  try {
    if (sym.options_source === "alpaca" && !force) {
      const keys = alpacaKeys();
      if (!keys) throw new Error("ALPACA_KEY_ID / ALPACA_SECRET_KEY not set");
      if (!(await usMarketOpen(keys))) {
        await logRun(sb, "collector", symbol, true, "market closed, skipped", t0);
        return json({ ok: true, skipped: "market closed" });
      }
    }
    const chain = sym.options_source === "deribit" ? await deribitChain(symbol) : await alpacaChain(symbol);
    const L = computeLevels(chain.contracts, chain.spot, { r: chain.r, band: chain.band });
    if (L.contracts === 0) throw new Error("no usable contracts (open interest / IV missing)");

    // Per-strike profile about once an hour.
    const { data: lastProf } = await sb.from("level_snapshots").select("ts").eq("symbol", symbol)
      .not("profile", "is", null).order("ts", { ascending: false }).limit(1).maybeSingle();
    const wantProfile = !lastProf || Date.now() - Date.parse(lastProf.ts) > 55 * 60e3;

    const { profile, ...levels } = L;
    const { error: insErr } = await sb.from("level_snapshots").insert({
      symbol, ...levels, source: chain.source,
      profile: wantProfile ? profile.map((p) => ({ k: p.k, coi: +p.coi.toFixed(2), poi: +p.poi.toFixed(2), cg: Math.round(p.cg), pg: Math.round(p.pg) })) : null,
    });
    if (insErr) throw new Error(`insert: ${insErr.message}`);

    // Same levels from options expiring within 30 days only (never fails the run).
    let near = "";
    try {
      const nc = nearExpiry(chain.contracts, Date.now(), 30);
      if (!nc.length) near = "; near30 skipped: no contracts";
      else {
        const { profile: _p, ...nl } = computeLevels(nc, chain.spot, { r: chain.r, band: chain.band });
        if (nl.contracts === 0) near = "; near30 skipped: no usable contracts";
        else {
          const { error: nErr } = await sb.from("near_levels").insert({ symbol, ...nl, max_dte: 30 });
          if (nErr) near = `; near30 skipped: ${nErr.message}`;
        }
      }
    } catch (e) { near = `; near30 skipped: ${e instanceof Error ? e.message : e}`; }

    // Raw chain once per day.
    const day = new Date().toISOString().slice(0, 10);
    const { data: arch } = await sb.from("raw_archives").select("day").eq("symbol", symbol).eq("day", day).maybeSingle();
    let archived = "";
    if (!arch) {
      const body = await gzip(chain.raw);
      const path = `${day}/${symbol}.json.gz`;
      const up = await sb.storage.from("chains").upload(path, body, { contentType: "application/gzip", upsert: true });
      if (!up.error) {
        await sb.from("raw_archives").insert({ symbol, day, path, bytes: body.length, rows: (chain.raw as any).rows.length });
        archived = ` archived ${Math.round(body.length / 1024)}KB`;
      } else archived = ` archive failed: ${up.error.message}`;
    }

    const msg = `${L.contracts} contracts, ${L.regime}, flip ${L.gamma_flip?.toFixed(2) ?? "none"}${wantProfile ? ", profile" : ""}${archived}${near}`;
    await logRun(sb, "collector", symbol, true, msg, t0);
    return json({ ok: true, symbol, ...levels, profile_rows: profile.length });
  } catch (e) {
    const msg = e instanceof Error ? e.message : String(e);
    await logRun(sb, "collector", symbol, false, msg, t0);
    return json({ ok: false, symbol, error: msg }, 500);
  }
});
