// Shared helpers for the collector and bot edge functions.
// Nothing here ever places an order: the bot keeps its own ledger, and Alpaca is
// used only for market data (paper endpoint for the clock / contract list).
import { createClient, type SupabaseClient } from "npm:@supabase/supabase-js@2";

export const ALPACA_PAPER = "https://paper-api.alpaca.markets";
export const ALPACA_DATA = "https://data.alpaca.markets";

export function admin(): SupabaseClient {
  return createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, {
    auth: { persistSession: false },
  });
}

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** Only pg_cron (which knows the secret) may trigger the functions. */
export async function authorized(req: Request, sb: SupabaseClient): Promise<boolean> {
  const s = req.headers.get("x-cron-secret");
  if (!s) return false;
  const { data, error } = await sb.rpc("verify_cron_secret", { s });
  return !error && data === true;
}

export interface AlpacaKeys { id: string; secret: string }

export function alpacaKeys(): AlpacaKeys | null {
  const id = Deno.env.get("ALPACA_KEY_ID"), secret = Deno.env.get("ALPACA_SECRET_KEY");
  return id && secret ? { id, secret } : null;
}

export async function alpacaGet(url: string, keys: AlpacaKeys | null): Promise<any> {
  const headers: Record<string, string> = {};
  if (keys) { headers["APCA-API-KEY-ID"] = keys.id; headers["APCA-API-SECRET-KEY"] = keys.secret; }
  const r = await fetch(url, { headers });
  if (!r.ok) throw new Error(`alpaca ${r.status} ${url.split("?")[0]}: ${(await r.text()).slice(0, 200)}`);
  return r.json();
}

export async function usMarketOpen(keys: AlpacaKeys): Promise<boolean> {
  const c = await alpacaGet(`${ALPACA_PAPER}/v2/clock`, keys);
  return c.is_open === true;
}

/** Total funding rate of a Deribit perpetual between two times, as a fraction of position value (public, no keys).
 *  Positive: longs paid shorts. */
export async function deribitFunding(instrument: string, startMs: number, endMs: number): Promise<number> {
  if (!(endMs > startMs)) return 0;
  const u = `https://www.deribit.com/api/v2/public/get_funding_rate_value?instrument_name=${instrument}` +
    `&start_timestamp=${Math.floor(startMs)}&end_timestamp=${Math.floor(endMs)}`;
  const r = await fetch(u);
  if (!r.ok) throw new Error(`deribit funding ${r.status}`);
  const v = (await r.json())?.result;
  if (typeof v !== "number" || !Number.isFinite(v)) throw new Error("deribit funding: bad response");
  return v;
}

export interface Quote { bid: number; ask: number; t: number }

/** Crypto quotes need no keys. pairs like "BTC/USD". */
export async function cryptoQuotes(pairs: string[]): Promise<Record<string, Quote>> {
  if (!pairs.length) return {};
  const d = await alpacaGet(`${ALPACA_DATA}/v1beta3/crypto/us/latest/quotes?symbols=${encodeURIComponent(pairs.join(","))}`, null);
  const out: Record<string, Quote> = {};
  for (const [k, q] of Object.entries<any>(d.quotes ?? {})) {
    if (q.bp > 0 && q.ap > 0) out[k] = { bid: q.bp, ask: q.ap, t: Date.parse(q.t) };
  }
  return out;
}

/** US stock quotes from the free IEX feed. */
export async function stockQuotes(symbols: string[], keys: AlpacaKeys): Promise<Record<string, Quote>> {
  if (!symbols.length) return {};
  const d = await alpacaGet(`${ALPACA_DATA}/v2/stocks/quotes/latest?feed=iex&symbols=${symbols.join(",")}`, keys);
  const out: Record<string, Quote> = {};
  for (const [k, q] of Object.entries<any>(d.quotes ?? {})) {
    if (q.bp > 0 && q.ap > 0 && q.ap >= q.bp) out[k] = { bid: q.bp, ask: q.ap, t: Date.parse(q.t) };
  }
  return out;
}

export interface Bar { ts: string; o: number; h: number; l: number; c: number; v: number }

/** 5-minute bars since `start` (ISO), keyed by the request symbol. Follows next_page_token. */
async function bars(base: string, symbols: string[], start: string, keys: AlpacaKeys | null): Promise<Record<string, Bar[]>> {
  const out: Record<string, Bar[]> = {};
  if (!symbols.length) return out;
  let token: string | null = null;
  for (let page = 0; page < 20; page++) {
    const url = `${base}symbols=${encodeURIComponent(symbols.join(","))}&timeframe=5Min&start=${encodeURIComponent(start)}&limit=10000` +
      (token ? `&page_token=${encodeURIComponent(token)}` : "");
    const d = await alpacaGet(url, keys);
    for (const [k, list] of Object.entries<any[]>(d.bars ?? {})) {
      (out[k] ??= []).push(...list.map((b) => ({ ts: b.t, o: b.o, h: b.h, l: b.l, c: b.c, v: b.v ?? 0 })));
    }
    token = d.next_page_token ?? null;
    if (!token) break;
  }
  return out;
}

export const cryptoBars = (pairs: string[], start: string) =>
  bars(`${ALPACA_DATA}/v1beta3/crypto/us/bars?`, pairs, start, null);

export const stockBars = (symbols: string[], start: string, keys: AlpacaKeys) =>
  bars(`${ALPACA_DATA}/v2/stocks/bars?feed=iex&`, symbols, start, keys);

export async function logRun(
  sb: SupabaseClient, job: string, symbol: string | null, ok: boolean, message: string, t0: number,
) {
  await sb.from("runs").insert({ job, symbol, ok, message: message.slice(0, 500), ms: Math.round(Date.now() - t0) });
}
