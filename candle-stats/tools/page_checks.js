// usage: node tools/page_checks.js --web web [--data "<folder with stats.js, bars.js, record.js, version.js>"]
//          [--only M07,M11,G] [--out "<folder for data copies and pictures>"]
// Page checks of web/index.html (the newcomer layout): checks M01-M27 and the table G, one fresh headless Chrome
// load per check, with the data states (older updater, no bars, no record, GitHub copy, ...) made as copies.
// Prints one line per check (`M07 PASS what was measured` / `M07 FAIL ...`), then one line per row of table G
// (`G01 PASS ...`), then `TOTAL pass=N fail=N`. Exit code 0 when nothing fails, else 1.
// It never writes into --web or --data: every changed data state is a copy under --out (default: a folder in %TEMP%).
// Needs Google Chrome and playwright-core, like tools/guide_shots.js: install playwright-core outside the repo and
// point NODE_PATH at its node_modules (see README).
'use strict';
const path = require('path');
const fs = require('fs');
const os = require('os');
const { pathToFileURL } = require('url');

const arg = (name, dflt) => { const i = process.argv.indexOf('--' + name); return i < 0 ? dflt : process.argv[i + 1]; };
const WEB = arg('web'), DATADIR = arg('data', WEB);
const OUT = path.resolve(arg('out', path.join(os.tmpdir(), 'candle-page-checks')));
if (!WEB) { console.log(fs.readFileSync(__filename, 'utf8').split('\n').slice(0, 9).join('\n')); process.exit(2); }

let chromium;
try {
  ({ chromium } = require('playwright-core'));
} catch (e) {
  console.error('playwright-core not found: install it outside the repo and set NODE_PATH to its node_modules (see README).');
  process.exit(2);
}
const ONLY = (arg('only', '') || '').split(',').map(s => s.trim().toUpperCase()).filter(Boolean)
  .map(s => /^M\d$/.test(s) ? 'M0' + s.slice(1) : s);
const want = id => !ONLY.length || ONLY.includes(id) || (id[0] == 'G' && ONLY.includes('G'));
const BASE = 'http://candle.test/';
const DATA = ['stats.js', 'bars.js', 'record.js', 'version.js'];
const VIEWS = ['live', 'check', 'strategy', 'stats/streaks', 'stats/shape', 'stats/combos', 'stats/sessions', 'stats/forming', 'data'];
const SIZES = [[1440, 900], [768, 1024], [390, 844]];
const norm = s => (s || '').replace(/\s+/g, '');
fs.mkdirSync(OUT, { recursive: true });

// ---------- data states: copies under --out (never touch --web or --data) ----------
const STATE_DEF = {
  // data of an older updater: no strategy, no since15, no sessions in the models (C3, M6)
  older: { stats: ';(function(S){delete S.strategy;delete S.since15;for(const g in S.model)for(const t in S.model[g]){const m=S.model[g][t];if(m)delete m.sessions;}})(window.KSTATS);' },
  nobars: { omit: ['bars.js'] },
  norecord: { omit: ['record.js'] },
  cloud: { cloud: true },
  // strategy.all['15m'] and ['1h'] deleted; cost, fees and spans kept (M26)
  nostrat: { stats: ";delete window.KSTATS.strategy.all['15m'];delete window.KSTATS.strategy.all['1h'];" },
  // a record.js without scored rows (M27)
  noscored: { record: ';window.KRECORD.groups=[];window.KRECORD.last=[];' },
};
const built = {};
function state(name) {
  if (!name) return DATADIR;
  if (built[name]) return built[name];
  const def = STATE_DEF[name], dir = path.join(OUT, 'states', name);
  fs.mkdirSync(dir, { recursive: true });
  for (const f of DATA) {
    const dst = path.join(dir, f), src = path.join(DATADIR, f);
    if (fs.existsSync(dst)) fs.unlinkSync(dst);
    if ((def.omit || []).includes(f) || !fs.existsSync(src)) continue;
    let extra = f == 'stats.js' ? def.stats : f == 'record.js' ? def.record : '';
    if (f == 'stats.js' && def.cloud) {
      const text = fs.readFileSync(src, 'utf8'), head = 'window.KSTATS={';
      fs.writeFileSync(dst, text.includes('"cloud":true') ? text : head + '"cloud":true,' + text.slice(head.length));
    } else if (extra) fs.writeFileSync(dst, fs.readFileSync(src, 'utf8') + extra);
    else fs.copyFileSync(src, dst);
  }
  return (built[name] = dir);
}

// ---------- page helpers ----------
const HELPERS = `window.__k = {
  t: el => el ? (el.textContent || '').replace(/\\s+/g, '') : null,
  it: el => el ? (el.innerText || '').replace(/\\s+/g, '') : null,
  vis: el => !!el && el.isConnected && (el.checkVisibility ? el.checkVisibility({ checkVisibilityCSS: true, opacityProperty: true }) : !!(el.offsetWidth || el.offsetHeight)),
  view: () => { const s = [...document.querySelectorAll('main>section')].find(s => !s.hidden); return s ? s.id : null; },
  pct: s => { const m = (s || '').match(/(\\d+(?:\\.\\d+)?)\\s*%/); return m ? m[1] : null; },
};`;
let browser;
function ignorable(text, url, o) {
  const s = url + ' ' + text;
  if (/fonts\.(googleapis|gstatic)\.com/.test(s)) return true;           // aborted on purpose
  if (/okx\.com/.test(s)) return true;                                   // the live feed's network state is the environment, not the page
  if (/favicon\.ico/.test(s)) return true;
  if (/Failed to load resource/.test(text) && url) {
    let nm = ''; try { nm = path.basename(new URL(url).pathname); } catch (e) { }
    if ((o.block || []).includes(nm)) return true;
    if (DATA.includes(nm) && !fs.existsSync(path.join(o.dataDir || DATADIR, nm))) return true; // a data file removed on purpose
  }
  return false;
}
async function openPage(o = {}) {
  const w = o.w || 1440, h = o.h || (w < 700 ? 844 : 900);
  o.dataDir = state(o.state);
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: w < 700 ? 2 : 1, isMobile: w < 700, hasTouch: w < 700, locale: 'zh-TW', timezoneId: 'Asia/Taipei' });
  const hangs = [];
  await ctx.route(/^https?:\/\/fonts\.(googleapis|gstatic)\.com\//, r => { if (o.fonts == 'hang') hangs.push(r); else r.abort().catch(() => { }); });
  await ctx.route(BASE + '**', route => {
    let p = decodeURIComponent(new URL(route.request().url()).pathname);
    if (p == '/') p = '/index.html';
    const name = path.basename(p);
    if ((o.block || []).includes(name)) return route.fulfill({ status: 404, body: 'not found' });
    const file = path.join(DATA.includes(name) ? o.dataDir : WEB, p);
    if (!fs.existsSync(file)) return route.fulfill({ status: 404, body: 'not found' });
    return route.fulfill({ path: file });
  });
  await ctx.addInitScript(HELPERS);
  for (const s of o.init || []) await ctx.addInitScript(s);
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push('pageerror: ' + String(e.message).split('\n')[0].slice(0, 160)));
  page.on('console', m => { if (m.type() != 'error') return; const u = (m.location() || {}).url || ''; const t = m.text(); if (!ignorable(t, u, o)) errors.push('console: ' + t.slice(0, 160)); });
  const close = async () => { for (const r of hangs) await r.abort().catch(() => { }); await ctx.close().catch(() => { }); };
  return { ctx, page, errors, close };
}
async function load(page, hash = 'live', file = '') {
  await page.goto(BASE + file + (hash ? '#' + hash : ''), { waitUntil: 'load', timeout: 30000 });
  if (!file && (hash == 'live' || !hash)) await waitLive(page); else await page.waitForTimeout(1200);
}
async function waitLive(page, ms = 15000) {
  await page.waitForFunction(() => {
    const b = document.querySelectorAll('#board button'); if (b.length < 40) return false;
    const c = document.querySelector('#c-BTC-15m'); return !!c && /%/.test(c.innerText);
  }, null, { timeout: ms }).catch(() => { });
  await page.waitForTimeout(700);
}
async function goTab(page, v) {
  await page.evaluate(h => { location.hash = h; }, v);
  await page.waitForTimeout(v == 'live' ? 700 : 450);
}
const openFolds = page => page.evaluate(() => { const ds = [...document.querySelectorAll('details')]; const was = ds.map(d => d.open); ds.forEach(d => { d.open = true; }); return was; });
const restoreFolds = (page, was) => page.evaluate(was => { [...document.querySelectorAll('details')].forEach((d, i) => { if (i < was.length) d.open = was[i]; }); }, was);
// choose an option like a person: a picker inside a closed fold is reached by opening that fold first
async function pick(page, sel, value) {
  await page.evaluate(s => { for (let d = document.querySelector(s); d; d = d.parentElement) if (d.tagName == 'DETAILS' && !d.open) d.querySelector(':scope > summary').click(); }, sel);
  await page.waitForTimeout(150);
  await page.locator(sel).selectOption(value, { timeout: 4000 });
}
async function withPage(o, fn) { const P = await openPage(o); try { return await fn(P.page, P.errors, P); } finally { await P.close(); } }
const short = (a, n = 6) => a.length > n ? a.slice(0, n).join('; ') + ` (+${a.length - n} more)` : a.join('; ');

// ---------- shared tour (M1, M2): every view, folds closed then all open ----------
const tours = {};
function tour(w, h) {
  const key = w + 'x' + h;
  if (!tours[key]) tours[key] = withPage({ w, h }, async (page, errors) => {
    await load(page, 'live');
    const out = [];
    for (const v of VIEWS) {
      const e0 = out.length ? errors.length : 0;
      await goTab(page, v);
      const a = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: innerWidth, view: __k.view() }));
      const was = await openFolds(page);
      await page.waitForTimeout(250);
      const b = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth }));
      await restoreFolds(page, was);
      out.push({ v, view: a.view, sw0: a.sw, sw1: b.sw, iw: a.iw, errs: errors.slice(e0) });
    }
    return out;
  });
  return tours[key];
}

// ---------- the checks ----------
const C = {};

// M1: every tab at three sizes, no page error
C.M01 = async () => {
  const bad = [], seen = [];
  for (const [w, h] of SIZES) {
    const t = await tour(w, h);
    for (const r of t) { seen.push(r.view); if (r.errs.length) bad.push(`${w} ${r.v}: ${r.errs[0]}`); if (r.view != r.v.split('/')[0]) bad.push(`${w} ${r.v}: tab not shown (visible: ${r.view})`); }
  }
  return [!bad.length, bad.length ? short(bad, 4) : `9 views x 3 sizes, no page error, no console error`];
};
// M2: no sideways scroll, folds closed and all open
C.M02 = async () => {
  const bad = [];
  for (const [w, h] of SIZES) for (const r of await tour(w, h)) {
    if (r.sw0 > r.iw) bad.push(`${w} ${r.v} closed ${r.sw0}>${r.iw}`);
    if (r.sw1 > r.iw) bad.push(`${w} ${r.v} open ${r.sw1}>${r.iw}`);
  }
  return [!bad.length, bad.length ? short(bad, 6) : 'scrollWidth <= innerWidth on 9 views x 3 sizes, folds closed and open'];
};
// M3: index.html from file:// (a copy of --web plus --data under --out); only today's requests
C.M03 = async () => {
  const dir = path.join(OUT, 'file');
  fs.rmSync(dir, { recursive: true, force: true });
  fs.cpSync(WEB, dir, { recursive: true, filter: s => !(DATA.includes(path.basename(s)) && path.dirname(path.resolve(s)) == path.resolve(WEB)) });
  for (const f of DATA) if (fs.existsSync(path.join(DATADIR, f))) fs.copyFileSync(path.join(DATADIR, f), path.join(dir, f));
  const root = pathToFileURL(dir).href;
  return withPage({}, async (page, errors) => {
    const odd = [];
    const ok = u => u.startsWith(root) || /^(data|blob):/.test(u) || /^(https|wss):\/\/[^/]*okx\.com\//.test(u) || /^https:\/\/fonts\.(googleapis|gstatic)\.com\//.test(u);
    page.on('request', r => { if (!ok(r.url())) odd.push(r.url().slice(0, 90)); });
    page.on('websocket', ws => { if (!ok(ws.url())) odd.push(ws.url().slice(0, 90)); });
    await page.goto(pathToFileURL(path.join(dir, 'index.html')).href + '#live', { waitUntil: 'load', timeout: 30000 });
    await waitLive(page);
    const views = [];
    for (const v of VIEWS) { await goTab(page, v); views.push(await page.evaluate(() => __k.view())); }
    const notShown = VIEWS.filter((v, i) => views[i] != v.split('/')[0]);
    const fails = [...errors.map(e => 'error ' + e), ...odd.map(u => 'request ' + u), ...notShown.map(v => 'not shown ' + v)];
    return [!fails.length, fails.length ? short(fails, 4) : `file:// load, 9 views, no page error; requests only file://, OKX, font host`];
  });
};
// M4: the font host never answers: text drawn at once, no page error (index.html and guide.html)
C.M04 = async () => {
  const res = [];
  for (const file of ['index.html', 'guide.html']) {
    res.push(await withPage({ fonts: 'hang' }, async (page, errors) => {
      const t0 = Date.now(); let dcl = true;
      try { await page.goto(BASE + file, { waitUntil: 'domcontentloaded', timeout: 6000 }); } catch (e) { dcl = false; }
      const tDcl = Date.now() - t0;
      const raf = await page.evaluate(() => new Promise(r => { let d = false; requestAnimationFrame(() => { d = true; r(true); }); setTimeout(() => { if (!d) r(false); }, 1500); })).catch(() => false);
      const h = await page.evaluate(() => { const e = document.querySelector('h1'); const r = e && e.getBoundingClientRect(); return { w: r ? Math.round(r.width) : 0, text: e ? e.innerText.trim().slice(0, 20) : '' }; }).catch(() => ({ w: 0, text: '' }));
      let shot = true;
      try { await page.screenshot({ path: path.join(OUT, 'M04-' + file.replace('.html', '') + '.png'), timeout: 5000 }); } catch (e) { shot = false; }
      await page.waitForTimeout(1500);
      const scripts = file == 'index.html' ? await page.evaluate(() => typeof D != 'undefined' && !!(document.querySelector('#livesub') || {}).textContent).catch(() => false) : true;
      const ok = dcl && raf && h.w > 0 && shot && scripts && !errors.length;
      return [ok, `${file}: DOMContentLoaded ${dcl ? tDcl + ' ms' : 'not within 6 s'}, frame ${raf ? 'drawn' : 'NOT drawn'}, h1 "${h.text}" ${h.w}px, picture ${shot ? 'ok' : 'timed out'}${file == 'index.html' ? ', scripts ' + (scripts ? 'ran' : 'did NOT run') : ''}${errors.length ? ', errors: ' + errors[0] : ''}`];
    }));
  }
  return [res.every(r => r[0]), res.map(r => r[1]).join(' | ')];
};
// M5: the GitHub copy: no start.bat on any tab with every fold open; #runby #updstop #recgap cloud wording
C.M05 = async () => withPage({ state: 'cloud' }, async (page, errors) => {
  await load(page, 'live');
  const hits = [];
  for (const v of VIEWS) {
    await goTab(page, v); await openFolds(page); await page.waitForTimeout(200);
    const s = await page.evaluate(() => (document.body.innerText.match(/[^。\n]*start\.bat[^。\n]*/g) || []).map(x => x.trim().slice(0, 60)));
    s.forEach(x => hits.push(v + ': ' + x));
  }
  const ids = await page.evaluate(() => ({ runby: (document.querySelector('#runby') || {}).textContent, updstop: (document.querySelector('#updstop') || {}).textContent, recgap: (document.querySelector('#recgap') || {}).textContent }));
  const fails = [...hits];
  if (ids.runby == null || !/GitHub/.test(ids.runby) || /start\.bat/.test(ids.runby)) fails.push('#runby: ' + ids.runby);
  if (ids.updstop == null || !norm(ids.updstop).includes(norm('雲端的更新晚了：GitHub 的排程每 15 分鐘跑一次，有時會延遲或漏跑'))) fails.push('#updstop: ' + ids.updstop);
  if (ids.recgap == null || !/GitHub/.test(ids.recgap) || /start\.bat/.test(ids.recgap)) fails.push('#recgap: ' + ids.recgap);
  if (errors.length) fails.push('error ' + errors[0]);
  return [!fails.length, fails.length ? short(fails, 4) : 'cloud data: no start.bat on 9 views with folds open; #runby, #updstop, #recgap hold the GitHub wording'];
});
// M6: data of an older updater
C.M06 = async () => withPage({ state: 'older' }, async (page, errors) => {
  await load(page, 'live');
  const f = [];
  const L = await page.evaluate(() => {
    const li = [...document.querySelectorAll('#trustl li')].map(e => __k.t(e));
    return {
      fresh: __k.t(document.querySelector('#fresh')), li,
      whattrust: __k.t(document.querySelector('#whattrust')),
      nowhead: __k.t(document.querySelector('#nowhead')),
      in100: typeof sigAll == 'function' ? (() => { try { return sigAll().in100; } catch (e) { return 'throws'; } })() : 'missing',
    };
  });
  if (!(L.fresh || '').includes('舊版更新器')) f.push('#fresh has no restart notice: ' + (L.fresh || '').slice(0, 40));
  if (L.in100 !== null) f.push('sigAll().in100 = ' + L.in100);
  if (!L.li.length || !L.li[0].includes('通過驗證') || !L.li[0].includes(norm('的數字才有一點預測力；有多準，看「驗證」頁。'))) f.push('#trustl item 1: ' + (L.li[0] || '(none)').slice(0, 50));
  if (L.li.some(x => x.includes('照訊號交易'))) f.push('#trustl item 4 present');
  // the form without a figure: 可以信多少：V的只有{pairs}，也只有一點預測力；其他都H。
  if (!L.whattrust || !L.whattrust.startsWith(norm('可以信多少：通過驗證的只有')) || !L.whattrust.includes(norm('，也只有一點預測力；其他都只是歷史。'))) f.push('#whattrust: ' + (L.whattrust || '(none)').slice(0, 50));
  const sig = L.nowhead && L.nowhead.startsWith('現在有');
  if (sig && L.nowhead.includes('過去這類訊號')) f.push('signal headline has a tail');
  await goTab(page, 'check');
  const K = await page.evaluate(() => {
    const rows = [...document.querySelectorAll('#rates tr')].filter(r => r.querySelector('td'));
    const first3 = rows.slice(0, 3).map(r => { const td = [...r.querySelectorAll('td')]; return td.slice(1, -1).map(c => c.textContent.trim()); });
    const n = document.querySelector('#ratesnote');
    return { find: __k.t(document.querySelector('#find')), first3, rows: rows.length, note: n ? (__k.vis(n) && !n.hidden) : null };
  });
  if ((K.find || '').includes('100次大約猜對')) f.push('#find part 2 has a figure');
  if (K.find == null) f.push('no #find');
  if (K.rows < 3 || K.first3.some(r => !r.length || r.some(c => c != '—'))) f.push('#rates rows 1-3: ' + JSON.stringify(K.first3).slice(0, 60));
  if (K.note !== true) f.push('#ratesnote ' + (K.note == null ? 'missing' : 'not visible'));
  await goTab(page, 'strategy');
  const ss = await page.evaluate(() => { const e = document.querySelector('#stratsum'); return e ? (e.hidden || !__k.vis(e)) : null; });
  if (ss !== true) f.push('#stratsum ' + (ss == null ? 'missing' : 'visible'));
  for (const v of VIEWS) await goTab(page, v);
  if (errors.length) f.push('error ' + errors[0]);
  return [!f.length, f.length ? short(f, 5) : `older data: restart notice, in100 null, fallback sentences, no tail${sig ? '' : ' (no signal now: tail not testable)'}, #rates rows 1-3 —, #ratesnote shown, #stratsum hidden, no page error`];
});
// M7: no bars.js
C.M07 = async () => withPage({ state: 'nobars' }, async (page, errors) => {
  await page.goto(BASE + '#live', { waitUntil: 'load', timeout: 30000 }); await page.waitForTimeout(3000);
  const f = [];
  const r = await page.evaluate(() => {
    const q = s => document.querySelector(s), key = q('#key');
    return {
      stat: __k.t(q('#stat')), what: __k.t(q('#what')), whattrust: __k.t(q('#whattrust')), routeline: __k.t(q('#routeline')),
      livesub: __k.t(q('#livesub')), li: [...document.querySelectorAll('#trustl li')].map(e => __k.t(e)), trust: __k.t(q('#trustbox')),
      key: __k.t(key), keyEls: key ? ['i.sq.v', 'i.sq:not(.v)', 'mark.up', 'mark.dn', 'i.tag'].filter(s => !key.querySelector(s)) : ['#key'],
    };
  });
  if (!(r.stat || '').includes('bars.js')) f.push('#stat: ' + (r.stat || '(none)').slice(0, 40));
  if (!r.what || !r.what.includes('這一頁估') || !r.what.includes(norm('它不會告訴你該買還是該賣。')) || !r.whattrust || !r.routeline) f.push('#what incomplete');
  if (!r.livesub || r.li.length < 2 || r.li.some(x => !x) || !(r.trust || '').includes(norm('這裡是歷史回測，不是投資建議。'))) f.push('#trustbox incomplete (livesub ' + (r.livesub ? 'ok' : 'empty') + ', ' + r.li.length + ' items)');
  const words = ['通過驗證', '只是歷史', '偏綠', '偏紅', '暫', '樣本太少', '成交太少', '休市'].filter(w => !(r.key || '').includes(w));
  if (words.length || r.keyEls.length) f.push('#key lacks ' + [...words, ...r.keyEls].join(','));
  for (const v of VIEWS) await goTab(page, v);
  if (errors.length) f.push('error ' + errors[0]);
  return [!f.length, f.length ? short(f, 4) : 'no bars.js: #stat names bars.js; #what, #trustbox, #key complete; no page error on 9 views'];
});
// M8: no record.js
C.M08 = async () => withPage({ state: 'norecord' }, async (page, errors) => {
  await load(page, 'check');
  const r = await page.evaluate(() => {
    const hid = s => { const e = document.querySelector(s); return e ? (e.hidden || !__k.vis(e)) : null; };
    const row = [...document.querySelectorAll('#rates tr')].find(tr => (tr.textContent || '').includes('上線後的實際紀錄'));
    return { recsum: hid('#recsum'), recpick: hid('#recpick'), recn: __k.t(document.querySelector('#recn')), row: row ? __k.t(row) : null };
  });
  const f = [];
  if (r.recsum !== true) f.push('#recsum ' + (r.recsum == null ? 'missing' : 'visible'));
  if (r.recpick !== true) f.push('#recpick ' + (r.recpick == null ? 'missing' : 'visible'));
  if (!(r.recn || '').includes('還沒有紀錄')) f.push('#recn: ' + (r.recn || '(none)').slice(0, 40));
  if (!r.row || !r.row.includes('還沒有')) f.push('#rates record row: ' + (r.row || '(none)').slice(0, 40));
  for (const v of VIEWS) await goTab(page, v);
  if (errors.length) f.push('error ' + errors[0]);
  return [!f.length, f.length ? short(f, 5) : 'no record.js: #recsum, #recpick hidden; #recn 還沒有紀錄; #rates record row 還沒有; no page error'];
});
// M9: help.js removed
C.M09 = async () => withPage({ block: ['help.js'] }, async (page, errors) => {
  await load(page, 'live');
  const f = [];
  let terms = 0;
  for (const v of VIEWS) { await goTab(page, v); terms += await page.evaluate(() => document.querySelectorAll('button.term').length); }
  const r = await page.evaluate(() => { const h = document.querySelector('#termhint'); return { hint: h ? (h.hidden || !__k.vis(h)) : null, dt: document.querySelectorAll('#glosslist dt').length }; });
  if (terms) f.push(terms + ' button.term');
  if (r.hint !== true) f.push('#termhint ' + (r.hint == null ? 'missing' : 'shown'));
  if (r.dt != 38) f.push('#glosslist dt = ' + r.dt);
  // the p.next links, from 即時 round to 即時
  const chain = await followNext(page);
  if (chain) f.push(chain);
  const m = await page.evaluate(() => ({ sum: __k.t(document.querySelector('#routesum')), seen: document.querySelectorAll('#views a.seen').length, line: __k.t(document.querySelector('#routeline')) }));
  if (m.sum != norm('看過 5 / 5 頁') || m.seen != 5 || !(m.line || '').startsWith('五頁你都看過了')) f.push(`route memory: routesum "${m.sum}", ${m.seen} ticks, routeline "${(m.line || '').slice(0, 12)}"`);
  if (errors.length) f.push('error ' + errors[0]);
  return [!f.length, f.length ? short(f, 5) : 'help.js gone: no page error, 0 button.term, #termhint hidden, 38 dt, p.next chain works, routesum 5/5 and 5 ticks'];
});
// follow the p.next links 即時 → 驗證 → 策略 → 統計 → 資料 → 即時; returns an error text or ''
async function followNext(page) {
  const order = ['live', 'check', 'strategy', 'stats', 'data', 'live'];
  await goTab(page, 'live');
  const bad = [];
  for (let i = 0; i < 5; i++) {
    const from = order[i], to = order[i + 1];
    const href = await page.evaluate(s => { const a = document.querySelector('#' + s + ' p.next a'); return a ? a.getAttribute('href') : null; }, from);
    if (href != '#' + to) { bad.push(`${from}: p.next ${href}`); await goTab(page, to); continue; }
    await page.locator('#' + from + ' p.next a').first().click({ timeout: 4000 }).catch(e => bad.push(from + ': click failed'));
    await page.waitForTimeout(600);
    const v = await page.evaluate(() => __k.view());
    if (v != to) bad.push(`${from} → ${v}`);
  }
  return bad.length ? 'p.next: ' + bad.join(', ') : '';
}
// M10: the board at 390 and 360: every #board button b fits, every i.tag inside its button.
// The real web font cannot be fetched here (no network): two font sets stand in, the page's own stack with the
// host aborted (Noto Sans TC is installed on this machine) and the stack forced to Microsoft JhengHei.
C.M10 = async () => {
  const out = [], f = [];
  for (const [w, h] of [[390, 844], [360, 800]]) for (const forced of [false, true]) {
    const init = forced ? [`addEventListener('DOMContentLoaded',()=>{const s=document.createElement('style');s.textContent='body,body *{font-family:"Microsoft JhengHei",system-ui,sans-serif!important}';document.head.append(s);});`] : [];
    await withPage({ w, h, init }, async (page) => {
      await load(page, 'live');
      await page.waitForTimeout(800);
      const r = await page.evaluate(() => {
        const bs = [...document.querySelectorAll('#board button b')];
        const over = bs.filter(b => b.scrollWidth > b.clientWidth).map(b => b.closest('button').id + ' ' + b.scrollWidth + '>' + b.clientWidth);
        const tags = [...document.querySelectorAll('#board button i.tag')];
        const out = tags.filter(t => t.getBoundingClientRect().right > t.closest('button').getBoundingClientRect().right + 0.01).map(t => t.closest('button').id);
        return { b: bs.length, over, tags: tags.length, out, figs: bs.filter(b => /%/.test(b.textContent)).length };
      });
      const tag = `${w}${forced ? ' JhengHei' : ''}`;
      if (r.b < 40) f.push(`${tag}: only ${r.b} b`);
      if (r.over.length) f.push(`${tag}: b overflows ${short(r.over, 3)}`);
      if (r.out.length) f.push(`${tag}: tag outside ${short(r.out, 3)}`);
      out.push(`${tag}: ${r.b} b (${r.figs} with %), ${r.tags} tags`);
      await page.screenshot({ path: path.join(OUT, `M10-${w}${forced ? '-jh' : ''}.png`), fullPage: false }).catch(() => { });
    });
  }
  return [!f.length, (f.length ? short(f, 4) + ' | ' : '') + out.join(', ') + ' (web font itself not fetchable offline)'];
};
// M11: 390 x 844, first load of #live, storage empty
C.M11 = async () => withPage({ w: 390, h: 844 }, async (page) => {
  await load(page, 'live');
  await page.evaluate(() => window.scrollTo(0, 0)); await page.waitForTimeout(200);
  const r = await page.evaluate(() => {
    const q = s => document.querySelector(s), rc = e => e ? e.getBoundingClientRect() : null;
    const wt = q('#whattrust'), h2 = q('#nowstrip h2'), nh = q('#nowhead');
    return { open: q('#what') ? q('#what').open : null, wt: wt && __k.vis(wt) ? Math.round(rc(wt).bottom) : null, h2: h2 && __k.vis(h2) ? Math.round(rc(h2).bottom) : null, nh: nh && __k.vis(nh) ? Math.round(rc(nh).top) : null, ih: innerHeight };
  });
  await page.screenshot({ path: path.join(OUT, 'M11-390.png') }).catch(() => { });
  const f = [];
  if (r.open !== true) f.push('#what ' + (r.open == null ? 'missing' : 'closed'));
  if (r.wt == null || r.wt > 844) f.push('#whattrust bottom ' + r.wt);
  if (r.h2 == null || r.h2 > 844) f.push('#nowstrip h2 bottom ' + r.h2);
  if (r.nh == null || r.nh >= 844) f.push('#nowhead top ' + r.nh);
  return [!f.length, `${f.length ? short(f) + ' | ' : ''}#whattrust bottom ${r.wt}, #nowstrip h2 bottom ${r.h2}, #nowhead top ${r.nh} (screen 844)`];
});
// M12: banned words in the page code
C.M12 = async () => {
  const files = ['index.html', 'ui.js', 'app.js', 'help.js', 'live.js', 'views.js', 'check.js', 'strat.js'];
  const hits = [], missing = [];
  for (const fl of files) {
    const p = path.join(WEB, fl);
    if (!fs.existsSync(p)) { missing.push(fl); continue; }
    const lines = fs.readFileSync(p, 'utf8').split('\n');
    lines.forEach((l, i) => { for (const w of ['命中', '勝率', '平常比例', '吃單']) { const n = l.split(w).length - 1; if (n) hits.push(`${fl}:${i + 1} ${w}${n > 1 ? ' x' + n : ''}`); } });
  }
  return [!hits.length, (hits.length ? hits.length + ' hits: ' + short(hits, 6) : '0 hits') + (missing.length ? ' (not present: ' + missing.join(',') + ')' : '')];
};
// M13: folds
const FOLD_VIEW = `(() => [...document.querySelectorAll('details')].map((d, i) => {
  const s = d.closest('main>section'), sv = d.closest('.subv');
  return { i, id: d.id || '', fold: d.classList.contains('fold'), level: d.getAttribute('data-level'), view: s ? s.id + (sv ? '/' + sv.id.slice(4) : '') : '' };
}))()`;
C.M13 = async () => withPage({}, async (page) => {
  await load(page, 'live');
  const folds = await page.evaluate(FOLD_VIEW);
  const f = [];
  const fl = folds.filter(d => d.fold);
  if (!fl.length) f.push('no details.fold');
  fl.filter(d => d.id != 'what' && d.level != '2').forEach(d => f.push(`${d.id || '#' + d.i} data-level=${d.level}`));
  // content drawn while closed (and #modelhow drawn before its fold is opened)
  await goTab(page, 'check');
  const mh = await page.evaluate(() => { const d = document.querySelector('#modelhowfold'), m = document.querySelector('#modelhow'); return { closed: d ? !d.open : null, text: m ? __k.t(m) : null }; });
  if (mh.closed !== true || !mh.text || mh.text == norm('說明整理中。')) f.push(`#modelhow before opening: fold ${mh.closed == null ? 'missing' : mh.closed ? 'closed' : 'open'}, text "${(mh.text || '').slice(0, 12)}"`);
  // each fold judged on its own tab (tabs are drawn when shown), before it is ever opened
  const empty = [];
  for (const v of [...new Set(fl.map(d => d.view))]) {
    await goTab(page, v == 'stats' ? 'stats/streaks' : v || 'live');
    (await page.evaluate(idx => idx.map(i => document.querySelectorAll('details')[i]).filter(d => !d.open && d.id != 'what')
      .filter(d => ![...d.children].filter(c => c.tagName != 'SUMMARY').map(c => c.textContent).join('').trim()).map(d => d.id || '(no id)'),
      fl.filter(d => d.view == v).map(d => d.i))).forEach(x => empty.push(x));
  }
  if (empty.length) f.push('empty while closed: ' + empty.join(','));
  // each opens and closes with a click, Enter and Space
  let tested = 0;
  for (const d of fl) {
    if (d.view) await goTab(page, d.view == 'stats' ? 'stats/streaks' : d.view);
    const sum = page.locator('details').nth(d.i).locator(':scope > summary');
    const st = () => page.evaluate(i => document.querySelectorAll('details')[i].open, d.i);
    const s0 = await st(); const bad = [];
    try {
      await sum.click({ timeout: 3000 }); if (await st() == s0) bad.push('click');
      await sum.click({ timeout: 3000 }); if (await st() != s0) bad.push('click back');
      await sum.focus(); await page.keyboard.press('Enter'); if (await st() == s0) bad.push('Enter');
      await page.keyboard.press('Enter'); if (await st() != s0) bad.push('Enter back');
      await page.keyboard.press('Space'); if (await st() == s0) bad.push('Space');
      await page.keyboard.press('Space'); if (await st() != s0) bad.push('Space back');
    } catch (e) { bad.push('not reachable: ' + String(e.message).split('\n')[0].slice(0, 50)); }
    tested++;
    if (bad.length) f.push(`${d.id || '#' + d.i}: ${bad.join('/')}`);
  }
  // addresses land on their block, none inside a fold
  for (const [addr, view, block] of [['record', 'check', 'record'], ['words', 'data', 'gloss'], ['update', 'data', 'upd']]) {
    await page.goto('about:blank');
    await page.goto(BASE + '#' + addr, { waitUntil: 'load', timeout: 30000 }); await page.waitForTimeout(1800);
    const r = await page.evaluate(b => { const e = document.getElementById(b); if (!e) return null; const rc = e.getBoundingClientRect(); return { view: __k.view(), top: Math.round(rc.top), ih: innerHeight, inFold: !!e.closest('details') }; }, block);
    if (!r) f.push(`#${addr}: no #${block}`);
    else if (r.view != view || r.top < 0 || r.top >= r.ih || r.inFold) f.push(`#${addr}: view ${r.view}, #${block} top ${r.top}${r.inFold ? ', inside a fold' : ''}`);
  }
  return [!f.length, f.length ? short(f, 6) : `${fl.length} folds: data-level ok, drawn while closed, ${tested} toggled by click/Enter/Space; #record #words #update land on their block`];
});
// M14: the selectors of I.5
const SUBIDS = ['streaklead', 'streak', 'shapes', 'ctx', 'pats', 'size', 'pair', 'heat', 'heatnote', 'combo', 'alt', 'align', 'sesfind', 'sest', 'hours', 'hn', 'insidelead', 'inside', 'formspan'];
C.M14 = async () => withPage({}, async (page) => {
  // #board .ph is the loading placeholder that guide_shots waits away: it must be what the board shows while loading
  // (strict reading: seen at least once during the first seconds of the load)
  let ph = false;
  await page.goto(BASE + '#live', { waitUntil: 'domcontentloaded', timeout: 30000 });
  for (let i = 0; i < 40 && !ph; i++) { ph = await page.evaluate(() => !!document.querySelector('#board .ph')).catch(() => false); if (!ph) await page.waitForTimeout(100); }
  await waitLive(page);
  const SEL = {
    live: [['#board button', 40], ['.top'], ['.filters'], ['#board button:has(i.tag):has(small span)'], ['#title'], ['#livesub'], ['#nowstrip'], ['#day'], ['#nowrows'], ['#lv'], ['#how'], ['#nowstrip .state'], ['#side #detail .note'], ['#detail .three', 3], ['#chart'], ['GROUP#match'], ['#views'], ['#views a', 5], ['#filters .in'], ['#mk'], ['#ses'], ['#tf'], ['#win']],
    strategy: [['#stratverdict'], ['#stratbt'], ['#stcost'], ['#stratbt > .group', 2], ['GROUP#walk']],
    check: [['#modelhow'], ['#cal'], ['#caln'], ['#sesval'], ['#record'], ['#recn'], ['#reclate'], ['#recsig'], ['#recoff'], ['GROUP#luck']],
    'stats/streaks': [['#subs'], ...['streaks', 'shape', 'combos', 'sessions', 'forming'].map(s => ['#sub-' + s]), ...SUBIDS.map(i => ['#' + i])],
    data: [['#mkts'], ['#cedge'], ['#srcnote']],
  };
  const f = []; let n = 0;
  for (const v of Object.keys(SEL)) {
    if (v != 'live') await goTab(page, v);
    const r = await page.evaluate(list => list.map(([s, k]) => {
      if (s.startsWith('GROUP')) { const e = document.querySelector(s.slice(5)); return [s, e && e.closest('.group') ? 1 : 0, k]; }
      return [s, document.querySelectorAll(s).length, k];
    }), SEL[v]);
    for (const [s, c, k] of r) { n++; if (k ? c != k && !(s == '#stratbt > .group' && c >= k) : c < 1) f.push(`${s.replace('GROUP', '.group around ')}: ${c}${k ? '/' + k : ''}`); }
    if (v == 'strategy') {
      const g = await page.evaluate(() => { const gs = document.querySelectorAll('#stratbt > .group'); return [gs[0] ? !!gs[0].querySelector('#strows') : false, gs[1] ? gs[1].textContent.includes('這幾張表合起來說了什麼') : false]; });
      if (!g[0] || !g[1]) f.push(`#stratbt > .group order: first has #strows ${g[0]}, second is the summary list ${g[1]}`);
    }
  }
  if (!ph) f.push('#board .ph never seen while loading');
  return [!f.length, f.length ? short(f, 8) : `${n + 1} selectors resolve on their tabs; #board button 40; #board .ph seen while loading`];
});
// M15: keyboard
C.M15 = async () => withPage({}, async (page) => {
  await load(page, 'live');
  const kinds = {}, miss = [], noring = [];
  // 驗證 first so that #routeline holds its link when 即時 is tested (k = 2)
  const order = ['check', 'live', 'strategy', 'stats/streaks', 'stats/shape', 'stats/combos', 'stats/sessions', 'stats/forming', 'data'];
  for (const v of order) {
    await goTab(page, v);
    await openFolds(page); await page.waitForTimeout(250);
    const info = await page.evaluate(v => {
      const vis = __k.vis, req = [];
      const add = (el, kind) => { if (!el || !vis(el)) return; if (!el.dataset.kq) el.dataset.kq = String(window.__kqn = (window.__kqn || 0) + 1); req.push({ id: el.dataset.kq, kind, name: (el.id || el.textContent || '').trim().slice(0, 16) }); };
      document.querySelectorAll('#views a').forEach(e => add(e, 'tab'));
      add(document.querySelector('#wordsbtn'), 'wordsbtn'); add(document.querySelector('#theme'), 'theme');
      document.querySelectorAll('button.term').forEach(e => add(e, 'term'));
      document.querySelectorAll('details > summary').forEach(e => add(e, 'fold summary'));
      document.querySelectorAll('select[data-pick]').forEach(e => add(e, 'picker'));
      if (v == 'live') {
        document.querySelectorAll('#routeline a').forEach(e => add(e, 'routeline link'));
        document.querySelectorAll('#nowlist button').forEach(e => add(e, 'strip row'));
        document.querySelectorAll('#board button').forEach(e => add(e, 'board cell'));
      }
      window.__kf = {};
      if (!window.__kl) {
        window.__kl = true;
        document.addEventListener('focusin', ev => {
          const el = ev.target, k = el && el.dataset && el.dataset.kq; if (!k) return;
          const cs = getComputedStyle(el);
          const ring = (cs.outlineStyle != 'none' && parseFloat(cs.outlineWidth) > 0) || (!!cs.boxShadow && cs.boxShadow != 'none');
          window.__kf[k] = window.__kf[k] || ring;
        }, true);
      }
      const nf = [...document.querySelectorAll('a[href],button,select,input,textarea,summary,[tabindex]:not([tabindex="-1"])')].filter(vis).length;
      if (document.activeElement) document.activeElement.blur();
      window.scrollTo(0, 0);
      return { req, nf };
    }, v);
    await page.mouse.click(2, 2).catch(() => { });
    const presses = Math.min(2 * info.nf + 10, 900);
    for (let i = 0; i < presses; i++) await page.keyboard.press('Tab');
    const got = await page.evaluate(() => window.__kf);
    for (const r of info.req) {
      kinds[r.kind] = (kinds[r.kind] || 0) + 1;
      if (!(r.id in got)) miss.push(`${v}: ${r.kind} ${r.name}`);
      else if (!got[r.id]) noring.push(`${v}: ${r.kind} ${r.name}`);
    }
  }
  const need = ['tab', 'wordsbtn', 'theme', 'term', 'fold summary', 'picker', 'routeline link', 'strip row', 'board cell'];
  const absent = need.filter(k => !kinds[k]);
  // a term: Enter or Space opens #tip with aria-expanded=true; Escape closes and gives the focus back
  await goTab(page, 'live');
  const tip = [];
  for (const key of ['Enter', 'Space']) {
    const t = page.locator('button.term').first();
    if (!(await t.count())) { tip.push('no term to press'); break; }
    await t.focus(); await page.keyboard.press(key); await page.waitForTimeout(200);
    const a = await page.evaluate(() => { const t = document.querySelector('button.term'), tp = document.querySelector('#tip'); return { exp: t.getAttribute('aria-expanded'), tip: tp ? !tp.hidden && __k.vis(tp) : null }; });
    if (a.exp != 'true' || !a.tip) tip.push(`${key}: aria-expanded ${a.exp}, #tip ${a.tip == null ? 'missing' : a.tip ? 'open' : 'closed'}`);
    await page.keyboard.press('Escape'); await page.waitForTimeout(200);
    const b = await page.evaluate(() => { const t = document.querySelector('button.term'), tp = document.querySelector('#tip'); return { back: document.activeElement === t, tip: tp ? !tp.hidden && __k.vis(tp) : null }; });
    if (!b.back || b.tip) tip.push(`${key}+Escape: focus ${b.back ? 'back' : 'lost'}, #tip ${b.tip ? 'still open' : 'closed'}`);
  }
  const f = [...absent.map(k => 'none found: ' + k), ...miss.slice(0, 5).map(m => 'not reached ' + m), ...noring.slice(0, 5).map(m => 'no ring ' + m), ...tip];
  if (miss.length > 5) f.push(`(${miss.length} not reached in all)`);
  if (noring.length > 5) f.push(`(${noring.length} without ring in all)`);
  return [!f.length, (f.length ? short(f, 8) + ' | ' : '') + 'reached: ' + Object.entries(kinds).map(([k, n]) => k + ' ' + n).join(', ')];
});
// M16: a focused strip row keeps the focus and the rows stay the same nodes
C.M16 = async () => withPage({}, async (page) => {
  await load(page, 'live');
  const n = await page.evaluate(() => { window.__rows = [...document.querySelectorAll('#nowlist button')]; if (window.__rows.length) window.__rows[0].focus(); return window.__rows.length; });
  if (!n) return [false, 'no row buttons in #nowlist'];
  await page.waitForTimeout(3000);
  const r = await page.evaluate(() => { const now = [...document.querySelectorAll('#nowlist button')]; return { focus: document.activeElement === window.__rows[0], same: now.length == window.__rows.length && now.every((b, i) => b === window.__rows[i]), n: now.length }; });
  return [r.focus && r.same, `${n} rows; after 3 s focus ${r.focus ? 'kept' : 'LOST'}, rows ${r.same ? 'same nodes' : 'REPLACED (' + r.n + ' now)'}`];
});
// M17: the route and its memory
const NEXTQ = { live: '1 即時：下一根 K 線，收綠還是收紅？', check: '2 驗證：這些機率可以信嗎？', strategy: '3 策略：照訊號交易，賺得到錢嗎？', stats: '4 統計：自己查歷史', data: '5 資料：多久更新、每個詞的意思' };
const routeState = page => page.evaluate(() => ({
  sum: __k.t(document.querySelector('#routesum')), seen: [...document.querySelectorAll('#views a.seen')].map(a => a.getAttribute('href')),
  line: __k.t(document.querySelector('#routeline')), link: (() => { const a = document.querySelector('#routeline a'); return a ? [a.getAttribute('href'), __k.t(a), a.className] : null; })(),
  dv: document.body.dataset.view || null,
}));
C.M17 = async () => {
  const f = [];
  for (const [w, h] of [[1440, 900], [390, 844]]) await withPage({ w, h }, async (page, errors) => {
    await load(page, 'live');
    let s = await routeState(page);
    if (s.sum != norm('看過 1 / 5 頁')) f.push(`${w} start: routesum "${s.sum}"`);
    if (s.seen.join() != '#live') f.push(`${w} start: seen [${s.seen}]`);
    if (s.line != norm('第一次來？照最上面 1 到 5 的順序看，每一頁最下面有「下一步」。')) f.push(`${w} start: routeline "${(s.line || '').slice(0, 15)}"`);
    if (s.dv != 'live') f.push(`${w}: body data-view ${s.dv}`);
    await goTab(page, 'check');
    s = await routeState(page);
    if (s.sum != norm('看過 2 / 5 頁')) f.push(`${w} after check: routesum "${s.sum}"`);
    await goTab(page, 'live');
    s = await routeState(page);
    if (!s.link || s.link[0] != '#strategy' || s.link[1] != norm(NEXTQ.strategy) || !/\bmore\b/.test(s.link[2])) f.push(`${w} back on live: routeline link ${JSON.stringify(s.link)}`);
    else if (s.line != norm('你看過 2 頁了，接下來：' + NEXTQ.strategy + '。')) f.push(`${w} back on live: routeline "${s.line}"`);
    for (const v of ['strategy', 'stats/streaks', 'data', 'live']) await goTab(page, v);
    s = await routeState(page);
    const five = st => st.sum == norm('看過 5 / 5 頁') && st.seen.length == 5 && st.line == norm('五頁你都看過了。想重看，從最上面的 1 到 5 任選一頁。');
    if (!five(s)) f.push(`${w} all five: routesum "${s.sum}", ${s.seen.length} ticks, routeline "${(s.line || '').slice(0, 10)}"`);
    await page.reload({ waitUntil: 'load' }); await page.waitForTimeout(1500);
    s = await routeState(page);
    if (!five(s)) f.push(`${w} after reload: routesum "${s.sum}", ${s.seen.length} ticks`);
    const chain = await followNext(page);
    if (chain) f.push(w + ' ' + chain);
    if (errors.length) f.push(`${w} error ${errors[0]}`);
  });
  // localStorage blocked
  await withPage({ init: [`try{Object.defineProperty(window,'localStorage',{configurable:true,get(){throw new DOMException('blocked','SecurityError')}})}catch(e){}`] }, async (page, errors) => {
    await load(page, 'live'); await goTab(page, 'check'); await goTab(page, 'live');
    const s = await routeState(page);
    if (s.sum != norm('看過 2 / 5 頁') || s.seen.length != 2) f.push(`storage blocked: routesum "${s.sum}", ${s.seen.length} ticks`);
    if (errors.length) f.push('storage blocked: ' + errors[0]);
  });
  // the feature table of D.8
  await withPage({}, async (page) => {
    await load(page, 'live');
    const rows = [
      ['live', 'tabs', () => { const i = [...document.querySelectorAll('#views a .tn i')].map(e => e.textContent.trim()).join(''); return i == '12345' && !!document.querySelector('#routeline') && document.querySelectorAll('p.next a').length == 5; }],
      ['live', 'folds', () => (__k.t(document.querySelector('#what p.hint')) || '').includes('前面有小三角形的標題，點一下會打開或收起來。')],
      ['live', 'terms (#termhint)', () => (__k.t(document.querySelector('#termhint')) || '') == '有虛線的字，點一下就有解釋。'],
      ['live', 'switch', () => (__k.t(document.querySelector('#how')) || '').includes('標題右邊的按鈕可以換成看「這根」。')],
      ['live', 'cell click', () => (__k.t(document.querySelector('#sidelead')) || '').includes('點表上任何一格，這裡會換成那一格的三個數字')],
      ['live', '期間', () => { const d = document.querySelector('#advfold'); return !!d && __k.t(d.querySelector('summary')).includes('進階：換一段期間來算') && __k.t(d).includes('是統計往回看多久'); }],
      ['check', 'record menus', () => { const sums = [...document.querySelectorAll('#record details.fold > summary .sum')].map(e => __k.t(e)); return (__k.t(document.querySelector('#recpick')) || '').includes('下面兩張圖和兩張表只看：') && sums.includes('每個時間軸一列；只跟著上面的「標的」變，不看「時間軸」。') && sums.includes('最新的在最上面；跟著上面的「標的」和「時間軸」變。'); }],
      ['strategy', 'backtest row', () => [...document.querySelectorAll('#strategy p.read')].some(p => __k.t(p).includes('點一列，就會看到它的規則和細節。'))],
      ['stats/streaks', 'stats menus', () => { const lead = document.querySelector('#stats > p.lead'); return !!lead && __k.t(lead).includes('上面四個選單決定要數哪些K線；下面有五種看法可以切換') && !!document.querySelector('#fixnote') && !!__k.t(document.querySelector('#scope')); }],
      ['data', 'gloss lead (terms, 名詞, 說明, theme)', () => { const l = document.querySelector('#gloss .lead'); return !!l && __k.t(l).includes('頁面上有虛線的字，點一下就會看到同一段解釋。') && __k.t(l).includes('右上角的「名詞」隨時可以回到這裡；它旁邊的「說明」是有圖的完整使用說明，再旁邊可以切換深色和淺色。'); }],
    ];
    for (const [v, name, fn] of rows) { await goTab(page, v); if (!(await page.evaluate(fn))) f.push('feature row: ' + name); }
  });
  return [!f.length, f.length ? short(f, 6) : 'route memory at 1440 and 390 (1/5, 2/5 + link, 5/5, reload), p.next chain, storage blocked, 10 feature rows'];
};
// M18: 期間 on 即時
C.M18 = async () => withPage({}, async (page, errors) => {
  await load(page, 'live');
  const f = [];
  const pickMonth = async () => {
    const v = await page.evaluate(() => { const s = document.querySelector('#livewin'); if (!s) return null; const o = [...s.options].find(o => o.textContent.trim() == '一個月'); return o ? o.value : ''; });
    if (v == null) return false;
    await pick(page, '#livewin', v); await page.waitForTimeout(800); return true;
  };
  if (!(await pickMonth())) return [false, 'no #livewin or no option 一個月'];
  let r = await page.evaluate(() => { const w = document.querySelector('#winwarn'); return { warn: w ? !w.hidden && __k.vis(w) : null, wt: __k.t(w), now: __k.t(document.querySelector('[data-now="win"]')), sum: __k.t(document.querySelector('#advfold > summary')) }; });
  if (!r.warn || !(r.wt || '').includes(norm('你現在看的不是預設：期間是「一個月」。'))) f.push(`#winwarn ${r.warn ? 'shown' : 'not shown'} "${(r.wt || '').slice(0, 20)}"`);
  if (r.now != '一個月' || !(r.sum || '').includes('現在：一個月')) f.push(`#advfold summary "${r.sum}"`);
  await goTab(page, 'stats/streaks');
  r = await page.evaluate(() => {
    const fl = document.querySelector('#filters'), winp = document.querySelector('#winp');
    const pressed = [...document.querySelectorAll('#win button')].find(b => b.getAttribute('aria-pressed') == 'true' || b.classList.contains('on'));
    const sr = document.querySelector('#statsreset');
    return { bar: fl ? !fl.hidden && __k.vis(fl) : null, winp: winp && winp.selectedOptions[0] ? winp.selectedOptions[0].textContent.trim() : null, pressed: pressed ? pressed.textContent.trim() : null, reset: sr ? !sr.hidden && __k.vis(sr) : null };
  });
  if (!r.bar) f.push('filter bar not shown on 統計');
  if (r.winp != '一個月' && r.pressed != '一個月') f.push(`filter bar 期間 shows ${r.pressed || r.winp}`);
  if (!r.reset) f.push('#statsreset ' + (r.reset == null ? 'missing' : 'hidden'));
  await goTab(page, 'live');
  const all = page.locator('[data-win="all"]');
  if (await all.count()) {
    await all.first().click({ timeout: 4000 }).catch(() => f.push('[data-win=all] not clickable')); await page.waitForTimeout(600);
    r = await page.evaluate(() => { const w = document.querySelector('#winwarn'); return { warn: w ? !w.hidden && __k.vis(w) : null, focus: document.activeElement ? document.activeElement.id : null }; });
    if (r.warn) f.push('#winwarn still shown after 改回全部');
    if (r.focus != 'title') f.push('focus after 改回全部: ' + r.focus);
  } else f.push('no [data-win="all"]');
  await pickMonth(); await goTab(page, 'stats/streaks');
  const sr = page.locator('#statsreset');
  if (await sr.count()) {
    await sr.click({ timeout: 4000 }).catch(() => f.push('#statsreset not clickable')); await page.waitForTimeout(600);
    r = await page.evaluate(() => { const s = document.querySelector('#statsreset'), winp = document.querySelector('#winp'); return { shown: !s.hidden && __k.vis(s), win: winp && winp.selectedOptions[0] ? winp.selectedOptions[0].textContent.trim() : null }; });
    if (r.shown) f.push('#statsreset still shown after 回到預設');
  }
  if (errors.length) f.push('error ' + errors[0]);
  return [!f.length, f.length ? short(f, 6) : '一個月: #winwarn, 現在：一個月, 統計 bar 一個月 + 回到預設; 改回全部 hides it and focuses #title; 回到預設 hides itself'];
});
// M19: marks on 即時
C.M19 = async () => withPage({}, async (page) => {
  await load(page, 'live'); await page.waitForTimeout(1500);
  const r = await page.evaluate(() => {
    const out = { n: 0, skip: 0, bad: [], sq4: document.querySelectorAll('#board [id$="-4h"] .sq.v, #board [id$="-1d"] .sq.v').length, title: __k.t(document.querySelector('#btitle')) };
    for (const b of document.querySelectorAll('#board button[id^="c-"]')) {
      const lab = b.getAttribute('aria-label') || '';
      if (!lab.includes('這根開盤預測')) { out.skip++; continue; }
      out.n++;
      const parts = lab.split('，'), open = parts[0] || '', next = parts.find(p => p.startsWith('下一根')) || '';
      const big = b.querySelector('b'), sm = b.querySelector('small');
      const bigM = !!big && (!!big.querySelector('.sq.v') || !!big.querySelector('mark'));
      const smM = !!sm && (!!sm.querySelector('.sq.v') || !!sm.querySelector('mark'));
      if (bigM != next.includes('（通過驗證）')) out.bad.push(b.id + ' big ' + (bigM ? 'marked' : 'grey') + ' vs label ' + (next.match(/（[^）]+）/) || ['?'])[0]);
      if (smM != open.includes('（通過驗證）')) out.bad.push(b.id + ' small ' + (smM ? 'marked' : 'grey') + ' vs label ' + (open.match(/（[^）]+）/) || ['?'])[0]);
    }
    return out;
  });
  const f = [...r.bad.slice(0, 5)];
  if (r.bad.length > 5) f.push(`(${r.bad.length} mismatches)`);
  if (!r.n) f.push(`no cell aria-label names 這根開盤預測 (${r.skip} cells)`);
  if (!(r.title || '').includes('下一根')) f.push('board not in the 下一根 view');
  if (r.sq4) f.push(r.sq4 + ' .sq.v in 4h/1d cells');
  const ids = await page.evaluate(() => [...document.querySelectorAll('#board button[id^="c-"]')].map(b => b.id));
  const pickIds = [...new Set(['c-BTC-15m', 'c-BTC-1h', ids.find(i => !i.startsWith('c-BTC')) || ''].filter(i => ids.includes(i)))];
  for (const id of pickIds) {
    await page.locator('#' + id).click({ timeout: 4000 }).catch(() => { }); await page.waitForTimeout(500);
    const now = await page.evaluate(() => { const e = document.querySelector('#detail [data-num="now"]'); return e ? e.querySelectorAll('.vt.v').length : null; });
    if (now == null) f.push(id + ': no [data-num="now"]'); else if (now) f.push(id + ': [data-num="now"] holds .vt.v');
  }
  return [!f.length, `${f.length ? short(f, 6) + ' | ' : ''}${r.n} labelled cells compared (${r.skip} without figures); 4h/1d .sq.v ${r.sq4}; now-row checked on ${pickIds.join(',')}`];
});
// M20: noindex
C.M20 = async () => {
  const f = [];
  for (const fl of ['index.html', 'guide.html']) {
    const p = path.join(WEB, fl);
    if (!fs.existsSync(p)) { f.push(fl + ' missing'); continue; }
    const t = fs.readFileSync(p, 'utf8');
    const ok = /<meta[^>]*name=["']robots["'][^>]*content=["'][^"']*noindex/i.test(t) || /<meta[^>]*content=["'][^"']*noindex[^"']*["'][^>]*name=["']robots["']/i.test(t);
    if (!ok) f.push(fl + ' has no robots noindex');
  }
  return [!f.length, f.length ? f.join('; ') : 'robots noindex in index.html and guide.html'];
};
// M21: the light theme: marks, tags, folds, the explanation box and the ticks readable; no colour typed outside the tokens
const CONTRAST = `(() => {
  const parse = c => { const m = (c || '').match(/rgba?\\(([^)]+)\\)/); if (!m) return null; const p = m[1].split(/[ ,\\/]+/).filter(Boolean).map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; };
  const lum = ({ r, g, b }) => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const cr = (a, b) => { const L1 = lum(a), L2 = lum(b); return (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05); };
  const bg = el => { for (let e = el; e && e.nodeType == 1; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); if (c && c.a > 0.5) return c; } return parse(getComputedStyle(document.documentElement).backgroundColor) || { r: 255, g: 255, b: 255 }; };
  const res = {}; const put = (k, v, min, name) => { const o = res[k] || (res[k] = { n: 0, worst: 99, at: '', min }); o.n++; if (v < o.worst) { o.worst = Math.round(v * 100) / 100; o.at = name; } };
  const vis = __k.vis;
  for (const e of document.querySelectorAll('.sq')) if (vis(e)) { const cs = getComputedStyle(e); const c = parse(e.classList.contains('v') ? cs.backgroundColor : cs.borderTopColor); if (c) put('square', cr(c, bg(e.parentElement)), 3, e.parentElement.id || e.className); }
  for (const e of document.querySelectorAll('.vt')) if (vis(e)) { put('tag text', cr(parse(getComputedStyle(e).color), bg(e)), 4.5, e.textContent.trim()); const b = parse(getComputedStyle(e, '::before').borderTopColor); if (b) put('tag square', cr(b, bg(e)), 3, e.textContent.trim()); }
  for (const e of document.querySelectorAll('details > summary')) if (vis(e)) put('fold summary', cr(parse(getComputedStyle(e).color), bg(e)), 4.5, (e.parentElement.id || '') + ' ' + e.textContent.trim().slice(0, 8));
  for (const e of document.querySelectorAll('mark')) if (vis(e)) put('signal block', cr(parse(getComputedStyle(e).color), bg(e)), 4.5, e.textContent.trim());
  for (const e of document.querySelectorAll('#views a.seen .tn')) { const s = getComputedStyle(e, '::after'); const c = parse(s.borderRightColor); if (s.content != 'none' && c) put('tab tick', cr(c, bg(e)), 3, e.textContent.trim()); }
  const tip = document.querySelector('#tip'); if (tip && !tip.hidden && vis(tip)) put('explanation box', cr(parse(getComputedStyle(tip.querySelector('p') || tip).color), bg(tip)), 4.5, '#tip');
  return res;
})()`;
C.M21 = async () => withPage({}, async (page, errors) => {
  await load(page, 'live');
  const f = [];
  await page.locator('#theme').click({ timeout: 4000 }).catch(() => f.push('#theme not clickable'));
  await page.waitForTimeout(300);
  let theme = await page.evaluate(() => document.documentElement.dataset.theme);
  if (theme != 'light') { await page.locator('#theme').click().catch(() => { }); await page.waitForTimeout(300); theme = await page.evaluate(() => document.documentElement.dataset.theme); }
  if (theme != 'light') f.push('theme is ' + theme);
  const all = {};
  const merge = r => { for (const [k, o] of Object.entries(r)) { const a = all[k] || (all[k] = { n: 0, worst: 99, at: '', min: o.min }); a.n += o.n; if (o.worst < a.worst) { a.worst = o.worst; a.at = o.at; } } };
  for (const v of VIEWS) { await goTab(page, v); const was = await openFolds(page); await page.waitForTimeout(200); merge(await page.evaluate(CONTRAST)); await restoreFolds(page, was); }
  await goTab(page, 'live');
  const t = page.locator('button.term').first();
  if (await t.count()) { await t.click().catch(() => { }); await page.waitForTimeout(300); merge(await page.evaluate(CONTRAST)); await page.keyboard.press('Escape'); }
  for (const k of ['square', 'tag text', 'tag square', 'fold summary', 'signal block', 'tab tick', 'explanation box']) {
    const o = all[k];
    if (!o) { f.push('none found: ' + k); continue; }
    if (o.worst < o.min) f.push(`${k} contrast ${o.worst} < ${o.min} at ${o.at}`);
  }
  // no colour literal in the page's own CSS files (today's inline tokens are left as they are)
  const lit = [];
  for (const fl of ['novice.css', 'live.css', 'check.css', 'strat.css']) {
    const p = path.join(WEB, fl); if (!fs.existsSync(p)) continue;
    const css = fs.readFileSync(p, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
    for (const m of css.matchAll(/\{([^{}]*)\}/g)) for (const d of m[1].split(';')) {
      const v = d.slice(d.indexOf(':') + 1);
      if (d.includes(':') && /#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(|\b(?:white|black|red|green|blue|gr[ae]y|yellow|orange|purple|pink|silver)\b/.test(v)) lit.push(fl + ': ' + d.trim().slice(0, 40));
    }
  }
  if (lit.length) f.push('colour literal: ' + short(lit, 3));
  if (errors.length) f.push('error ' + errors[0]);
  const sum = Object.entries(all).map(([k, o]) => `${k} ${o.n} (min ${o.worst})`).join(', ');
  return [!f.length, (f.length ? short(f, 6) + ' | ' : '') + 'light theme: ' + sum];
});
// M22: local pickers
C.M22 = async () => withPage({}, async (page, errors) => {
  await load(page, 'check');
  const f = [];
  const snap = () => page.evaluate(() => {
    const h = s => { const e = document.querySelector(s); return e ? e.innerHTML : null; };
    const sec = document.querySelector('#check'); let rest = null;
    if (sec) { const c = sec.cloneNode(true); const r = c.querySelector('#record'); if (r) r.remove(); rest = c.innerHTML; }
    return { recsum: h('#recsum'), recsig: h('#recsig'), recoff: h('#recoff'), recall: h('#recall'), reclog: h('#reclog'), rest };
  });
  const has = await page.evaluate(() => ['#recmk', '#rectf', '#handmk'].filter(s => !document.querySelector(s)));
  if (has.length) return [false, 'missing ' + has.join(', ')];
  const opts = sel => page.evaluate(s => [...document.querySelector(s).options].map(o => o.value), sel);
  const FOUR = ['recsig', 'recoff', 'recall', 'reclog'];
  let base = await snap(), mkDone = null;
  for (const v of (await opts('#recmk')).filter(v => v != (base && 0)).slice(0, 6)) {
    const cur = await page.evaluate(() => document.querySelector('#recmk').value); if (v == cur) continue;
    await pick(page, '#recmk', v); await page.waitForTimeout(600);
    const s = await snap();
    if (s.recsum != base.recsum) f.push('#recsum changed with #recmk');
    if (s.rest != base.rest) f.push('驗證 outside 實際紀錄 changed with #recmk');
    const ch = FOUR.filter(k => s[k] != base[k]);
    base = s;
    if (ch.length) { mkDone = v + ' (' + ch.join(',') + ')'; break; }
  }
  if (!mkDone) f.push('#recmk changed none of the two charts and two tables');
  let tfDone = null;
  for (const v of (await opts('#rectf')).slice(0, 4)) {
    const cur = await page.evaluate(() => document.querySelector('#rectf').value); if (v == cur) continue;
    await pick(page, '#rectf', v); await page.waitForTimeout(600);
    const s = await snap();
    if (s.recsum != base.recsum) f.push('#recsum changed with #rectf');
    if (s.rest != base.rest) f.push('驗證 outside 實際紀錄 changed with #rectf');
    if (s.recall != base.recall) f.push('#recall changed with #rectf (it follows 標的 only)');
    const ch = ['recsig', 'recoff', 'reclog'].filter(k => s[k] != base[k]);
    base = s;
    if (ch.length) { tfDone = v + ' (' + ch.join(',') + ')'; break; }
  }
  if (!tfDone) f.push('#rectf changed none of the charts or #reclog');
  const sums = await page.evaluate(() => [...document.querySelectorAll('#record details.fold > summary .sum')].map(e => __k.t(e)));
  if (!sums.includes(norm0('每個時間軸一列；只跟著上面的「標的」變，不看「時間軸」。')) || !sums.includes(norm0('最新的在最上面；跟著上面的「標的」和「時間軸」變。'))) f.push('fold lines: ' + sums.join(' / ').slice(0, 60));
  const tfChosen = await page.evaluate(() => document.querySelector('#rectf').value);
  await goTab(page, 'strategy');
  const ssnap = () => page.evaluate(() => { const sec = document.querySelector('#strategy'); const c = sec.cloneNode(true); const r = c.querySelector('#handfold'); if (r) r.remove(); const h = document.querySelector('#hand'); return { hand: h ? h.innerHTML : null, rest: c.innerHTML }; });
  let sb = await ssnap(), handDone = null;
  for (const v of (await opts('#handmk')).slice(0, 6)) {
    const cur = await page.evaluate(() => document.querySelector('#handmk').value); if (v == cur) continue;
    await pick(page, '#handmk', v); await page.waitForTimeout(600);
    const s = await ssnap();
    if (s.rest != sb.rest) f.push('策略 outside #handfold changed with #handmk');
    if (s.hand != sb.hand) { handDone = v; break; }
    sb = s;
  }
  if (!handDone) f.push('#handmk did not change #hand');
  const mkChosen = await page.evaluate(() => document.querySelector('#handmk').value);
  await goTab(page, 'stats/streaks');
  const bar = await page.evaluate(() => ({ mk: (document.querySelector('#mk') || {}).value, tf: (document.querySelector('#tfp') || {}).value }));
  if (bar.mk != mkChosen) f.push(`統計 #mk ${bar.mk} != ${mkChosen}`);
  if (bar.tf != tfChosen) f.push(`統計 #tfp ${bar.tf} != ${tfChosen}`);
  if (errors.length) f.push('error ' + errors[0]);
  return [!f.length, f.length ? short([...new Set(f)], 6) : `#recmk ${mkDone}, #rectf ${tfDone}, #recsum and the rest of 驗證 unchanged, #recall ignores 時間軸, fold lines ok, #handmk changes #hand only, 統計 bar shows ${mkChosen}/${tfChosen}`];
});
function norm0(s) { return norm(s); }
// M23: the historical mark
C.M23 = async () => withPage({}, async (page, errors) => {
  await load(page, 'live');
  const f = [];
  const box = (sels) => page.evaluate(sels => sels.map(s => {
    const e = document.querySelector(s); if (!e) return [s, null];
    const t = e.textContent.replace(/\s+/g, ''), bare = [];
    for (const m of t.matchAll(/偏[綠紅]/g)) if (t.slice(Math.max(0, m.index - 2), m.index) != '明顯') bare.push(t.slice(Math.max(0, m.index - 4), m.index + 2));
    return [s, { mark: e.querySelectorAll('mark').length, sq: e.querySelectorAll('.sq').length, bare }];
  }), sels);
  const plan = [['live', ['#matchfold']], ['strategy', ['#rulesfold', '#handfold']], ...['streaks', 'shape', 'combos', 'sessions', 'forming'].map(s => ['stats/' + s, ['#sub-' + s]])];
  const marksOut = [];
  for (const [v, sels] of plan) {
    await goTab(page, v); const was = await openFolds(page); await page.waitForTimeout(250);
    for (const [s, r] of await box(sels)) {
      if (!r) { f.push(s + ' missing'); continue; }
      if (r.mark || r.sq) f.push(`${s}: ${r.mark} mark, ${r.sq} .sq`);
      if (r.bare.length) f.push(`${s}: 偏 without 明顯 "${r.bare[0]}"${r.bare.length > 1 ? ' x' + r.bare.length : ''}`);
    }
    await restoreFolds(page, was);
  }
  for (const v of VIEWS) {
    await goTab(page, v); const was = await openFolds(page);
    (await page.evaluate(() => [...document.querySelectorAll('mark')].filter(m => !m.closest('#key,#nowlist,#board,#detail')).map(m => (m.parentElement.closest('[id]') || {}).id + ':' + m.textContent.trim()))).forEach(x => marksOut.push(x));
    await restoreFolds(page, was);
  }
  if (marksOut.length) f.push('mark outside #key/#nowlist/#board/#detail: ' + short([...new Set(marksOut)], 3));
  await goTab(page, 'strategy');
  const r = await page.evaluate(() => {
    const hr = [...document.querySelectorAll('#rules tr')].find(tr => tr.querySelector('th'));
    const th = hr ? [...hr.querySelectorAll('th')].map(e => e.textContent.trim()) : [];
    const hf = document.querySelector('#handfold .fdr'), sest = document.querySelector('#sest'), sf = sest && sest.closest('.group') ? sest.closest('.group').querySelector('.fdr') : null;
    return { th2: th[1] || null, hand: hf ? hf.textContent : null, sest: sf ? sf.textContent : null };
  });
  if (r.th2 != '下一根明顯偏') f.push('#rules second header: ' + r.th2);
  for (const [k, t] of [['#hand note', r.hand], ['#sest note', r.sest]]) if (!t || !t.includes('容易延續') || !t.includes('容易反轉')) f.push(k + ': ' + (t || '(none)').slice(0, 30));
  // index.html source: 偏綠／偏紅 without 明顯 only inside #key
  const src = fs.readFileSync(path.join(WEB, 'index.html'), 'utf8');
  const stat = await page.evaluate(src => {
    const doc = new DOMParser().parseFromString(src, 'text/html'), out = [];
    const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) {
      const t = n.nodeValue;
      for (const m of t.matchAll(/偏[綠紅]/g)) {
        let before = t.slice(Math.max(0, m.index - 2), m.index);
        if (before.length < 2) { const prev = (n.parentElement && n.previousSibling ? n.previousSibling.textContent : '') || ''; before = (prev + before).slice(-2); }
        if (before != '明顯' && !(n.parentElement && n.parentElement.closest('#key'))) out.push((n.parentElement.closest('[id]') || {}).id + ':' + t.slice(Math.max(0, m.index - 4), m.index + 2).trim());
      }
    }
    return out;
  }, src);
  if (stat.length) f.push('index.html 偏 without 明顯 outside #key: ' + short(stat, 3));
  if (errors.length) f.push('error ' + errors[0]);
  return [!f.length, f.length ? short(f, 7) : 'no mark/.sq in #match, #rules, #hand, 5 sub-views; every 偏 has 明顯; #rules 下一根明顯偏; notes name 容易延續/容易反轉; marks only in #key/#nowlist/#board/#detail; index.html bare 偏 only in #key'];
});
// M24: the "how often right" figure, 期間 = 全部
C.M24 = async () => withPage({ w: 390, h: 844 }, async (page, errors) => {
  await load(page, 'live');
  const f = [];
  const N = re => t => { const m = (t || '').match(/100次大約猜對(\d+)次/); return m ? +m[1] : null; };
  const L = await page.evaluate(() => {
    let in100 = 'missing'; try { if (typeof sigAll == 'function') in100 = sigAll().in100; } catch (e) { in100 = 'throws'; }
    // the rule of the spec, computed here independently: passing sessions only
    const sp = ss => { let n = 0, g = 0; for (const s of ss || []) if (s && s.pass && s.marks && s.marks.n) { n += s.marks.n; g += s.marks.n * s.marks.right; } return n ? { n, right: g / n } : { n: 0 }; };
    const ms = []; for (const g in D.model) for (const t in D.model[g]) { const m = D.model[g][t]; if (m && m.useful) ms.push(m.sessions || []); }
    const all = sp(ms.flat());
    const fmt = z => z.n ? (100 * z.right).toFixed(1) + '|' + z.n : '—';
    const wt = document.querySelector('#whattrust');
    return { in100, mine: all.n ? Math.round(100 * all.right) : null, li1: __k.t(document.querySelector('#trustl li')), wt: __k.t(wt), wtShown: __k.vis(wt), exp: [ms.map(s => fmt(sp(s))), ms.map(s => fmt(sp(s.slice(5)))), ms.map(s => fmt(sp(s.slice(0, 5))))] };
  });
  const n1 = N()(L.li1), n2 = N()(L.wt);
  await goTab(page, 'check');
  const K = await page.evaluate(() => {
    const rows = [...document.querySelectorAll('#rates tr')].filter(r => r.querySelector('td'));
    const pick = w => rows.find(r => (r.querySelector('td') || {}).textContent.includes(w));
    const cells = r => r ? [...r.querySelectorAll('td')].slice(1, -1).map(td => { const t = td.textContent.replace(/\s+/g, ''); const p = t.match(/(\d+(?:\.\d+)?)%/), n = t.match(/([\d,]+)次/); return p && n ? (+p[1]).toFixed(1) + '|' + n[1].replace(/,/g, '') : t == '—' ? '—' : '?' + t.slice(0, 12); }) : null;
    return { find: __k.t(document.querySelector('#find')), r: [cells(pick('有訊號時')), cells(pick('盤後和週末')), cells(pick('其他通過的時段'))] };
  });
  const n3 = N()(K.find);
  if (L.in100 == null || typeof L.in100 != 'number') f.push('sigAll().in100 = ' + L.in100);
  else if (L.in100 != L.mine) f.push(`sigAll().in100 ${L.in100} != passing-session pool ${L.mine}`);
  const want = typeof L.in100 == 'number' ? L.in100 : L.mine;
  for (const [k, n] of [['#trustl item 1', n1], ['#whattrust', n2], ['#find part 2', n3]]) if (n !== want) f.push(`${k} N=${n}`);
  if (!L.wtShown) f.push('#whattrust not shown at 390');
  const sortS = a => [...a].sort().join(' ');
  ['row 1', 'row 2', 'row 3'].forEach((name, i) => {
    if (!K.r[i]) f.push('#rates ' + name + ' missing');
    else if (sortS(K.r[i]) != sortS(L.exp[i])) f.push(`#rates ${name} [${K.r[i].join(' ')}] expected [${L.exp[i].join(' ')}]`);
  });
  if (errors.length) f.push('error ' + errors[0]);
  return [!f.length, f.length ? short(f, 6) : `N = ${want} in #trustl, #whattrust, #find and sigAll(); #rates rows 1-3 = passing-session pools [${L.exp[0].join(' ')}]`];
});
// M25: the first figure of a 現在 row
C.M25 = async () => {
  const f = [], seen = [];
  for (const [w, h] of SIZES) await withPage({ w, h }, async (page) => {
    await load(page, 'live');
    const r = await page.evaluate(() => [...document.querySelectorAll('#nowlist button')].map(b => {
      const a = b.querySelector('[id$="-a"]') || b.querySelector('.c'); const sm = a ? a.querySelector('small') : null;
      return { id: b.dataset.m + '-' + b.dataset.t, lab: sm ? sm.innerText.replace(/\s+/g, '') : null, fig: a ? __k.pct(a.innerText.replace(sm ? sm.innerText : '', '')) : null };
    }));
    if (!r.length) { f.push(`${w}: no rows in #nowlist`); return; }
    const want = w > 760 ? '這根開盤預測' : '開盤預測';
    r.filter(x => x.lab != want).forEach(x => f.push(`${w} ${x.id}: label "${x.lab}"`));
    const first = r.find(x => x.fig) || r[0];
    await page.locator('#nowlist button').nth(r.indexOf(first)).click({ timeout: 4000 }).catch(() => f.push(w + ': row not clickable'));
    await page.waitForTimeout(600);
    const d = await page.evaluate(() => { const e = document.querySelector('#detail [data-num="open"]'); const fg = e && (e.querySelector('.fig') || e); return fg ? __k.pct(fg.innerText) : 'none'; });
    if (!first.fig || d != first.fig) f.push(`${w} ${first.id}: row figure ${first.fig} vs detail open ${d}`);
    seen.push(`${w}: ${r.length} rows "${r[0].lab}", ${first.id} ${first.fig}=${d}`);
  });
  return [!f.length, (f.length ? short(f, 5) + ' | ' : '') + seen.join('; ')];
};
// M26: no stand-alone backtest
C.M26 = async () => withPage({ state: 'nostrat' }, async (page, errors) => {
  await load(page, 'strategy');
  const r = await page.evaluate(() => { const s = document.querySelector('#stratsum'); return { v: __k.t(document.querySelector('#stratverdict')), sum: s ? (s.hidden || !__k.vis(s)) : null }; });
  const f = [];
  if (!(r.v || '').includes(norm0x('這份資料沒有可以扣掉手續費比較的回測。'))) f.push('#stratverdict: ' + (r.v || '(none)').slice(0, 40));
  if (r.sum !== true) f.push('#stratsum ' + (r.sum == null ? 'missing' : 'shown'));
  if (errors.length) f.push('error ' + errors[0]);
  return [!f.length, f.length ? f.join('; ') : '#stratverdict holds today\'s sentence, #stratsum hidden'];
});
function norm0x(s) { return norm(s); }
// M27: a record without scored rows
C.M27 = async () => withPage({ state: 'noscored' }, async (page, errors) => {
  await load(page, 'check');
  const r = await page.evaluate(() => { const n = document.querySelector('#recaxisnote'); return { sig: __k.t(document.querySelector('#recsig')), off: __k.t(document.querySelector('#recoff')), note: n ? (n.hidden || !__k.vis(n)) : null }; });
  const f = [];
  if (!(r.sig || '').includes('還沒有對完的通過驗證預測')) f.push('#recsig: ' + (r.sig || '(none)').slice(0, 40));
  if (!(r.off || '').includes('這一類還沒有對完的紀錄')) f.push('#recoff: ' + (r.off || '(none)').slice(0, 40));
  if (r.note !== true) f.push('#recaxisnote ' + (r.note == null ? 'missing' : 'shown'));
  if (errors.length) f.push('error ' + errors[0]);
  return [!f.length, f.length ? f.join('; ') : 'both charts show their empty text, #recaxisnote hidden'];
});

// ---------- table G: today's item -> the new place ----------
// each: [id, view, function evaluated in the page returning [ok, detail]]
const G = [
  ['G01', 'live', () => { const a = document.querySelector('a.brand'); return [!!a && a.getAttribute('href') == '#live' && __k.t(a).includes('K線機率'), a ? 'a.brand ' + a.getAttribute('href') : 'no a.brand']; }],
  ['G02', 'live', () => {
    const exp = [['#live', '1', '即時', '現在怎麼看'], ['#check', '2', '驗證', '可以信嗎'], ['#strategy', '3', '策略', '賺得到錢嗎'], ['#stats', '4', '統計', '自己查歷史'], ['#data', '5', '資料', '資料和名詞']];
    const a = [...document.querySelectorAll('#views a')];
    const got = a.map(e => [e.getAttribute('href'), (e.querySelector('.tn i') || {}).textContent, __k.t(e.querySelector('.tn')), __k.t(e.querySelector('small'))]);
    const ok = a.length == 5 && exp.every((x, i) => got[i][0] == x[0] && got[i][1] == x[1] && got[i][2] == x[1] + x[2] && got[i][3] == x[3]);
    return [ok, ok ? 'five numbered tabs in the new order with their questions' : JSON.stringify(got).slice(0, 120)];
  }],
  ['G03', 'live', () => { const g = document.querySelector('.side a[href="guide.html"]'), t = document.querySelector('#theme'); const ok = !!g && __k.it(g) == '使用說明' && !!t && t.tagName == 'BUTTON'; return [ok, `guide link "${g ? __k.it(g) : '-'}" at 1440, #theme ${t ? t.tagName : 'missing'}`]; }],
  ['G03', 'live', () => { const g = document.querySelector('.side a[href="guide.html"]'); return [!!g && __k.it(g) == '說明', `guide link "${g ? __k.it(g) : '-'}" at 390`]; }, 390],
  ...[['live', '即時', '下一根 K 線，收綠還是收紅？'], ['check', '驗證', '這些機率可以信嗎？'], ['strategy', '策略', '照訊號交易，賺得到錢嗎？'], ['stats/streaks', '統計', '自己查：某種情況之後，下一根怎麼走？'], ['data', '資料', '資料哪裡來？這些詞是什麼意思？']].map(([v, name, q]) =>
    ['G04', v, new Function(`const t = __k.t(document.querySelector('#title')); const ok = t == ${JSON.stringify(q.replace(/\s+/g, ''))} && document.title.includes(${JSON.stringify(name)}); return [ok, ${JSON.stringify(v)} + ': h1 "' + t + '", title "' + document.title + '"'];`)]),
  ['G05', 'live', () => { const s = document.querySelector('#livewin'), fl = document.querySelector('#filters'); const ok = !!s && s.tagName == 'SELECT' && s.dataset.pick == 'win' && !!s.closest('details#advfold') && !!s.closest('#boardcard') && s.options.length > 1 && !!document.querySelector('#winwarn') && !!fl && (fl.hidden || !__k.vis(fl)); return [ok, s ? `#livewin in #advfold ${!!s.closest('#advfold')}, ${s.options.length} options, bar hidden ${fl && (fl.hidden || !__k.vis(fl))}` : 'no #livewin']; }],
  ['G06', 'strategy', () => { const s = document.querySelector('#handmk'), fl = document.querySelector('#filters'); const ok = !!s && s.dataset.pick == 'mk' && !!s.closest('details#handfold') && s.options.length > 1 && !!fl && (fl.hidden || !__k.vis(fl)); return [ok, s ? `#handmk in #handfold ${!!s.closest('#handfold')}, ${s.options.length} options` : 'no #handmk']; }],
  ['G07', 'check', () => { const a = document.querySelector('#recmk'), b = document.querySelector('#rectf'), fl = document.querySelector('#filters'); const ok = !!a && !!b && a.dataset.pick == 'mk' && b.dataset.pick == 'tf' && !!a.closest('#recpick #recmk, #recpick') && !!document.querySelector('#record #recpick') && !!fl && (fl.hidden || !__k.vis(fl)); return [ok, `#recmk ${!!a}, #rectf ${!!b}, in #record #recpick ${!!(a && a.closest('#recpick'))}`]; }],
  ['G08', 'stats/streaks', () => { const fl = document.querySelector('#filters'); const miss = ['#mk', '#ses', '#tf', '#tfp', '#win', '#winp', '#fixnote', '#statsreset'].filter(s => !document.querySelector(s)); return [!!fl && !fl.hidden && __k.vis(fl) && !miss.length, `bar shown ${!!fl && !fl.hidden}, missing ${miss.join(',') || 'none'}`]; }],
  ['G09', 'stats/forming', () => { const n = document.querySelector('#fixnote'); const t = __k.t(n) || ''; const titles = document.querySelectorAll('#filters [title]').length; return [!!n && __k.vis(n) && /固定為「|有些選項不能選/.test(t) && titles > 0, `#fixnote "${t.slice(0, 30)}", ${titles} titles kept`]; }],
  ['G10', 'live', () => { const a = __k.t(document.querySelector('#advfold')) || ''; return [!document.querySelector('#winnote') && a.includes('「驗證」頁和實際紀錄也只用「全部」'), `#winnote ${document.querySelector('#winnote') ? 'present' : 'removed'}, #advfold names 全部 ${a.includes('實際紀錄也只用「全部」')}`]; }],
  ['G11', 'live', () => { const s = document.querySelector('#livesub'), h = document.querySelector('#trustbox > h2'); return [!!s && !!h && h.nextElementSibling === s && !!__k.t(s), s ? `#livesub parent ${s.parentElement.id}, text ${__k.t(s).slice(0, 20)}` : 'no #livesub']; }],
  ['G12', 'live', () => { const st = document.querySelector('#intro #nowstrip'); const miss = st ? ['#daynow', '#nowrows', '#soon', '#stat', '#fresh', 'a[href="#update"]'].filter(s => !st.querySelector(s)) : ['#intro #nowstrip']; const h = st && st.querySelector('h2'); const l = st && st.querySelector('a[href="#update"]'); const ok = !miss.length && __k.t(h) == '現在看這裡' && __k.t(l) == '多久更新一次？'; return [ok, `missing ${miss.join(',') || 'none'}, h2 "${h ? __k.t(h) : ''}"`]; }],
  ['G13', 'live', () => { const d = document.querySelector('#day'), p = d && d.previousElementSibling; const ok = !!p && p.matches('p.daylab') && __k.t(p).includes('今天的時段（台灣時間）；直線是現在。'); return [ok, p ? `before #day: ${p.className} "${__k.t(p).slice(0, 20)}"` : 'no #day']; }],
  ['G14', 'live', () => { const c = document.querySelector('#boardcard'); const miss = c ? ['#btitle', '#lv', '#board', '#key'].filter(s => !c.querySelector(s)) : ['#boardcard']; const k = document.querySelector('#key'), b = document.querySelector('#board'); const before = k && b && (k.compareDocumentPosition(b) & 4); return [!miss.length && !!before, `missing ${miss.join(',') || 'none'}, #key above #board ${!!before}`]; }],
  ['G15', 'live', () => { const h = document.querySelector('#how'), b = document.querySelector('#board'), l = document.querySelector('#howlong'); const ok = !!h && !!b && !!(h.compareDocumentPosition(b) & 4) && !!__k.t(h) && !!l && !!l.closest('details#howmore') && !!__k.t(l); return [ok, `#how above board ${!!(h && b && h.compareDocumentPosition(b) & 4)}, #howlong in #howmore ${!!(l && l.closest('#howmore'))} "${l ? __k.t(l).slice(0, 15) : ''}"`]; }],
  ['G16', 'live', () => {
    const s = document.querySelector('#side'), d = document.querySelector('#detail');
    const three = d ? ['open', 'now', 'next'].map(n => d.querySelector(`.three[data-num="${n}"]`)) : [];
    const labs = three.map(t => t ? (__k.t(t.querySelector('.lab')) || '')[0] : null);
    const notes = d ? [...d.querySelectorAll(':scope > .note')] : [];
    const ok = !!s && !!s.querySelector('#sidelead') && !!s.querySelector('#chart') && three.every(Boolean) && labs.join('') == '①②③' && !!d.querySelector('p.order') && notes.length > 0 && !!(three[2].compareDocumentPosition(notes[notes.length - 1]) & 4) && !!(document.querySelector('#sidelead').compareDocumentPosition(d) & 4);
    return [ok, `#sidelead ${!!(s && s.querySelector('#sidelead'))}, rows ${labs.join('')}, p.order ${!!(d && d.querySelector('p.order'))}, shape note under rows ${notes.length}`];
  }],
  ['G17', 'live', () => { const d = document.querySelector('#matchfold'); const ok = !!d && d.tagName == 'DETAILS' && d.classList.contains('fold') && d.classList.contains('group') && !!d.querySelector('#match') && !!d.querySelector('p.fdr'); return [ok, d ? `#matchfold ${d.tagName} ${d.className}, #match ${!!d.querySelector('#match')}` : 'no #matchfold']; }],
  ['G18', 'strategy', () => { const v = document.querySelector('#strategy #stratverdict'), s = document.querySelector('#strategy #stratspan'); const t = __k.t(v) || ''; return [!!v && !!s && !!t && t != '讀取回測結果中…', `#stratverdict "${t.slice(0, 25)}", #stratspan ${!!s}`]; }],
  ['G19', 'strategy', () => { const t = __k.t(document.querySelector('#strategy')) || ''; const ok = !t.includes('上面的「標的」只用在') && t.includes('回測只用比特幣。下面摺起來的三塊是10個標的的歷史統計') && !!document.querySelector('#handfold #handmk'); return [ok, `old note ${t.includes('上面的「標的」只用在') ? 'still there' : 'gone'}, scope note ${t.includes('回測只用比特幣')}, picker in #handfold ${!!document.querySelector('#handfold #handmk')}`]; }],
  ['G20', 'strategy', () => { const b = document.querySelector('#stratbt'), s = document.querySelector('#stratsum'); const t = __k.t(b) || ''; const ok = !!b && t.includes('手續費要多準才打平') && !!b.querySelector('.stseg') && !!b.querySelector('#strows') && !!b.querySelector('#stpanel') && t.includes('這幾張表合起來說了什麼') && !!s && !!(s.compareDocumentPosition(b) & 4); return [ok, `#stratbt parts ${!!(b && b.querySelector('#strows'))}, #stratsum above ${!!(s && b && s.compareDocumentPosition(b) & 4)}`]; }],
  ['G21', 'strategy', () => { const w = document.querySelector('#walk'); return [!!w && !!w.closest('details#walkfold'), `#walk in #walkfold ${!!(w && w.closest('#walkfold'))}`]; }],
  ['G22', 'strategy', () => { const r = document.querySelector('#rules'), n = document.querySelector('#rn'); return [!!r && !!n && !!r.closest('details#rulesfold') && !!n.closest('details#rulesfold'), `#rules, #rn in #rulesfold ${!!(r && r.closest('#rulesfold'))}`]; }],
  ['G23', 'strategy', () => { const d = document.querySelector('details#handfold'); const ok = !!d && !!d.querySelector('#handh') && !!d.querySelector('#hand') && (__k.t(d.querySelector('.fdr')) || '').includes('容易延續'); return [ok, d ? `#handh ${!!d.querySelector('#handh')}, #hand ${!!d.querySelector('#hand')}, note "${(__k.t(d.querySelector('.fdr')) || '').slice(0, 12)}"` : 'no details#handfold']; }],
  ['G24', 'strategy', () => { const c = document.querySelector('#strategy p.note.closing'), t = document.querySelector('#trustbox p.note'); const s = '這裡是歷史回測，不是投資建議。'; return [__k.t(c) == s && __k.t(t) == s, `策略 closing ${__k.t(c) == s}, #trustbox note ${__k.t(t) == s}`]; }],
  ['G25', 'check', () => { const l = document.querySelector('#check > p.lead'); return [!!l && __k.t(l).startsWith('兩種檢查。'), `lead "${l ? __k.t(l).slice(0, 15) : ''}"`]; }],
  ['G26', 'check', () => { const f = document.querySelector('#find'), g = f && f.closest('.group'); const h = g && g.querySelector('h2'); return [!!h && __k.t(h) == '結論：哪些通過？' && !!__k.t(f), `h2 "${h ? __k.t(h) : ''}", #find ${f ? __k.t(f).length : 0} chars`]; }],
  ['G27', 'check', () => { const m = document.querySelector('#modelhow'); const t = __k.t(m) || ''; return [!!m && !!m.closest('details#modelhowfold') && !!t && t != '說明整理中。', `#modelhow in #modelhowfold ${!!(m && m.closest('#modelhowfold'))}, ${t.length} chars`]; }],
  ['G28', 'check', () => { const c = document.querySelector('#cal'), n = document.querySelector('#caln'), r = document.querySelectorAll('#rates tr td').length; return [!!c && !!n && !!c.closest('details#calfold') && !!n.closest('details#calfold') && r > 0, `#cal, #caln in #calfold ${!!(c && c.closest('#calfold'))}, #rates cells ${r}`]; }],
  ['G29', 'check', () => { const s = document.querySelector('#sesval'), g = document.querySelector('#ratesg'); const h = s && s.querySelector('h2'); return [!!s && !!g && g.nextElementSibling === s && __k.t(h) == '哪個時段比較準？' && !!s.querySelector('table'), `h2 "${h ? __k.t(h) : ''}", right after #ratesg ${!!(g && g.nextElementSibling === s)}, table ${!!(s && s.querySelector('table'))}`]; }],
  ['G30', 'check', () => { const r = document.querySelector('#record'); const miss = r ? ['#recn', '#reclate', '#recsig', '#recoff', '#recaxisnote', '#recgap', '#recsum', '#recpick'].filter(s => !r.querySelector(s)) : ['#record']; return [!miss.length, 'missing ' + (miss.join(',') || 'none')]; }],
  ['G31', 'check', () => { const ok = [['#rech', '#recall'], ['#recl', '#reclog']].map(([h, t]) => { const e = document.querySelector(h), d = e && e.closest('details.fold'); return !!d && !!e.closest('summary') && !!d.querySelector(t) && !!d.closest('#record'); }); return [ok.every(Boolean), `#rech fold ${ok[0]}, #recl fold ${ok[1]}`]; }],
  ['G32', 'check', () => { const d = document.querySelector('#luckg'); const h = d && d.querySelector('summary h2'); return [!!d && d.tagName == 'DETAILS' && d.classList.contains('group') && !!d.querySelector('#luck') && !!d.querySelector('#luckn') && __k.t(h) == '會不會只是運氣？', d ? `${d.tagName}.${d.className}, h2 "${h ? __k.t(h) : ''}"` : 'no #luckg']; }],
  ['G33', 'stats/streaks', () => { const miss = ['#scope', '#subs', '#sub-streaks', '#sub-shape', '#sub-combos', '#sub-sessions', '#sub-forming', '#statread', '#statsreset'].filter(s => !document.querySelector(s)); const l = document.querySelector('#stats > p.lead'); return [!miss.length && !!l && __k.t(l).startsWith('這一頁全部'), `missing ${miss.join(',') || 'none'}, lead "${l ? __k.t(l).slice(0, 10) : ''}"`]; }],
  ['G34', 'data', () => { const l = document.querySelector('#data > p.lead'); return [__k.t(l) == '這一頁回答三件事：多久更新一次、每個詞的意思、資料從哪裡來。', `lead "${l ? __k.t(l).slice(0, 20) : ''}"`]; }],
  ['G35', 'data', () => { const g = document.querySelectorAll('#data > .group')[2]; return [!!g && !!g.querySelector('#mkts'), `third block holds #mkts ${!!(g && g.querySelector('#mkts'))}`]; }],
  ['G36', 'data', () => { const g = [...document.querySelectorAll('#data .group')].find(x => __k.t(x.querySelector('h2')) == '資料從哪裡來，數字怎麼讀'); const ok = !!g && !!g.querySelector('#srcnote') && !!g.querySelector('#cedge') && g.querySelectorAll('li').length == 4 && __k.t(g.querySelector('li')).includes('15分K來自OKX'); return [ok, g ? `${g.querySelectorAll('li').length} items, #srcnote ${!!g.querySelector('#srcnote')}, #cedge ${!!g.querySelector('#cedge')}` : 'no group 資料從哪裡來，數字怎麼讀']; }],
  ['G37', 'data', () => { const li = [...document.querySelectorAll('#upd li')]; const ok = li.length == 4 && __k.t(li[0]).includes('價格：由OKX即時推送') && !!li[1].querySelector('#runby'); return [ok, `#upd ${li.length} items, #runby in item 2 ${!!(li[1] && li[1].querySelector('#runby'))}`]; }],
  ['G38', 'data', () => { const dt = document.querySelectorAll('#gloss #glosslist dt').length; const keys = ['win', 'ses', 'pass', 'signal', 'cur', 'open', 'now', 'next', 'lean', 'avg', 'count', 'err', 'rank', 'slip', 'fund']; const miss = keys.filter(k => !document.querySelector('dt#t-' + k)); const lean = __k.t(document.querySelector('dt#t-lean')); return [dt == 38 && !miss.length && lean == '明顯偏綠／明顯偏紅', `${dt} dt, missing ${miss.map(k => 't-' + k).join(',') || 'none'}, t-lean "${lean}"`]; }],
];
async function runG() {
  const res = {};
  const add = (id, ok, d) => { const r = res[id] || (res[id] = { ok: true, d: [] }); r.ok = r.ok && ok; r.d.push(d); };
  for (const w of [1440, 390]) await withPage({ w }, async (page) => {
    await load(page, 'live');
    let cur = 'live';
    for (const [id, v, fn, ww] of G) {
      if ((ww || 1440) != w || !want(id)) continue;
      if (v != cur) { await goTab(page, v); cur = v; }
      try { const [ok, d] = await page.evaluate(fn); add(id, ok, d); } catch (e) { add(id, false, 'error ' + String(e.message).split('\n')[0].slice(0, 80)); }
    }
    if (w != 1440) return;
    // G39: old and new addresses
    if (want('G39')) {
      const bad = [];
      for (const [a, view, extra] of [['sessions', 'stats', 'sub-sessions'], ['shape', 'stats', 'sub-shape'], ['streaks', 'stats', 'sub-streaks'], ['combos', 'stats', 'sub-combos'], ['forming', 'stats', 'sub-forming'], ['record', 'check', 'record'], ['trust', 'check', ''], ['notes', 'data', ''], ['words', 'data', 'gloss'], ['update', 'data', 'upd']]) {
        await page.goto('about:blank'); await page.goto(BASE + '#' + a, { waitUntil: 'load', timeout: 30000 }); await page.waitForTimeout(1200);
        const r = await page.evaluate(x => { const e = x ? document.getElementById(x) : null; const shown = !x || (e && __k.vis(e)); const inView = !x || x.startsWith('sub-') || (e && e.getBoundingClientRect().top < innerHeight && e.getBoundingClientRect().bottom > 0); return { view: __k.view(), shown, inView }; }, extra);
        if (r.view != view || !r.shown || !r.inView) bad.push(`#${a} → ${r.view}${r.shown ? '' : ' (' + extra + ' not shown)'}${r.inView ? '' : ' (not in view)'}`);
      }
      const ids = await page.evaluate(() => ['trust', 'words', 'update'].filter(i => document.getElementById(i)));
      if (ids.length) bad.push('element with id ' + ids.join(','));
      add('G39', !bad.length, bad.length ? short(bad, 4) : '10 addresses land; no element has id trust/words/update');
    }
    // G40: stored choices
    if (want('G40')) {
      await page.goto(BASE + '#live', { waitUntil: 'load' }); await page.waitForTimeout(800);
      const t0 = await page.evaluate(() => document.documentElement.dataset.theme);
      await page.locator('#theme').click().catch(() => { }); await page.waitForTimeout(300);
      const r = await page.evaluate(() => { let k = null, s = null; try { k = localStorage.getItem('ktheme'); s = JSON.parse(localStorage.getItem('kstat3') || 'null'); } catch (e) { } return { theme: document.documentElement.dataset.theme, k, keys: s ? Object.keys(s) : [] }; });
      const miss = ['mk', 'ses', 'tf', 'win'].filter(k => !r.keys.includes(k));
      add('G40', r.k == r.theme && r.theme != t0 && !miss.length, `ktheme ${r.k} (theme ${t0}→${r.theme}), kstat3 keys missing ${miss.join(',') || 'none'}`);
      await page.locator('#theme').click().catch(() => { });
    }
  });
  return res;
}

// ---------- run ----------
(async () => {
  browser = await chromium.launch({ channel: 'chrome', headless: true });
  const ids = Object.keys(C).filter(want);
  const results = {};
  const timeout = (p, ms) => Promise.race([p, new Promise((_, rej) => setTimeout(() => rej(new Error('timed out after ' + ms / 1000 + ' s')), ms))]);
  // M1 and M2 share their tours; the rest run three at a time
  let next = 0;
  const worker = async () => {
    while (next < ids.length) {
      const id = ids[next++];
      const t0 = Date.now();
      try { const [ok, d] = await timeout(C[id](), 150000); results[id] = [ok, d]; }
      catch (e) { results[id] = [false, 'crashed: ' + String(e.message).split('\n')[0].slice(0, 150)]; }
    }
  };
  const gWanted = G.some(g => want(g[0])) || want('G39') || want('G40');
  const gp = gWanted ? timeout(runG(), 200000).catch(e => ({ __err: String(e.message) })) : Promise.resolve(null);
  await Promise.all([worker(), worker(), worker()]);
  const gres = await gp;
  let pass = 0, fail = 0;
  const line = (id, ok, d) => { console.log(`${id} ${ok ? 'PASS' : 'FAIL'} ${String(d).replace(/\s*\n\s*/g, ' ')}`); ok ? pass++ : fail++; };
  for (const id of ids) line(id, results[id][0], results[id][1]);
  if (gres) {
    const gids = [...new Set([...G.map(g => g[0]), 'G39', 'G40'])].filter(want).sort();
    for (const id of gids) {
      if (gres.__err) line(id, false, 'crashed: ' + gres.__err);
      else if (!gres[id]) line(id, false, 'not run');
      else line(id, gres[id].ok, gres[id].d.join(' | '));
    }
  }
  console.log(`TOTAL pass=${pass} fail=${fail}`);
  await browser.close();
  process.exit(fail ? 1 : 0);
})().catch(async e => { console.log('crashed: ' + e.stack); try { await browser.close(); } catch (x) { } process.exit(1); });
