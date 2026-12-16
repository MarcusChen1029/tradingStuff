#!/usr/bin/env node
/* Regenerates every picture of web/guide.html from a served copy of the page.

   node tools/guide_shots.js <base-url> [--only name,name] [--out dir] [--draft] [--no-html]

   <base-url>  where web/ is served, e.g. http://127.0.0.1:5197/ (python -m http.server 5197 in web/)
   --only      make only these pictures (names as in SHOTS below)
   --out       folder for the PNGs (default: web/guide next to this script's folder)
   --draft     allow the selectors in LATER to be missing (a page without the 驗證/策略 additions);
               each missing one is printed and its callout skipped. Without --draft a missing selector stops the run.
   --no-html   do not rewrite the width/height attributes of the <img> tags in web/guide.html

   Needs playwright-core and Google Chrome (channel "chrome"). playwright-core is not a dependency of the
   project: install it outside the repo (npm install --prefix "%TEMP%\pw" playwright-core) and point NODE_PATH
   at that node_modules folder (see README).

   Every callout is drawn from an element selector: a box around the element(s) and a numbered badge.
   Numbers follow the order of the marks, and guide.html's numbered lists follow the same order. */
'use strict';
const path = require('path');
const fs = require('fs');
let chromium;
try {
  ({ chromium } = require('playwright-core'));
} catch (e) {
  console.error('playwright-core not found: install it outside the repo and set NODE_PATH to its node_modules (see README).');
  process.exit(2);
}

const args = process.argv.slice(2);
const flag = n => args.includes(n);
const val = n => { const i = args.indexOf(n); return i >= 0 ? args[i + 1] : null; };
const BASE = args.find(a => /^https?:\/\//.test(a));
if (!BASE) {
  console.error('usage: node tools/guide_shots.js <base-url> [--only a,b] [--out dir] [--draft] [--no-html]');
  process.exit(2);
}
const ROOT = BASE.endsWith('/') ? BASE : BASE + '/';
const OUT = path.resolve(val('--out') || path.join(__dirname, '..', 'web', 'guide'));
const ONLY = (val('--only') || '').split(',').filter(Boolean);
const DRAFT = flag('--draft');
// ids added by the 驗證/策略 work (web/check.js, web/strat.js); a page built before it lacks them
const LATER = ['#sesval', '#reclate', '#cedge', '#srcnote'];

/* A target is a CSS selector string, or {sel, text, nth, up, sub}:
   text = keep elements whose text contains it; nth = keep only that one (0-based);
   up = replace each by its closest ancestor matching up; sub = then select inside each. */
/* A mark is [target, badge position, gap]: position two letters, t/m/b then l/c/r (default tl).
   A shot's right = the clip's right edge at most this many css px from the page's left edge (default: the window). */
const col = (table, n) => `${table} tr>:nth-child(${n})`;
// the first board cell that shows a model estimate (「暫」) and an opening prediction under it;
// in a session that did not pass, 比特幣 15 分 shows only the plain rate and its small line is empty
const cell = sub => ({ sel: '#board button:has(i.tag):has(small span)', nth: 0, sub });
const SHOTS = [
  // 即時
  { name: 'live-board', view: 'live', area: ['#title', '#livesub', '#nowstrip', '#day', { sel: '#board', up: '.card' }], marks: [
    ['#nowrows', 'tl'], ['#day', 'bl'], ['#lv', 'tc'], [cell('b'), 'tr', 2], [cell('small'), 'mr', 2],
    [cell('.tilt'), 'br', 3], [{ sel: '#board button', text: '成交太少', nth: 0 }, 'tr', 1], ['#how', 'bl'], ['#nowstrip .state', 'tr']] },
  { name: 'live-detail', view: 'live', area: ['#side'], marks: [
    ['#detail .note', 'tl'], [{ sel: '#detail .three', nth: 0 }, 'tl'], [{ sel: '#detail .three', nth: 1 }, 'tl'],
    [{ sel: '#detail .three', nth: 2 }, 'tl'], ['#chart', 'bl', -6]], pad: 14 },
  { name: 'live-match', view: 'live', area: [{ sel: '#match', up: '.group' }], right: 948, marks: [
    [col('#match', 2), 'bc', -2], [col('#match', 3), 'bc', -2], [col('#match', 4), 'bc', 3]] },
  { name: 'live-phone', view: 'live', phone: true, area: ['#nowstrip', { sel: '#board', up: '.card' }], marks: [
    ['#nowrows', 'tl'], [cell(), 'tr', 1], ['#lv', 'tl']], pad: 10 },
  // 策略
  { name: 'strategy', view: 'strategy', area: ['#title', '#stratverdict', '#stratbt'], marks: [['#stratverdict', 'tl'], ['#stcost', 'tl'],
    [{ sel: '#stratbt > .group', nth: 0 }, 'tl'], [{ sel: '#stratbt > .group', nth: 1 }, 'tl']] },
  { name: 'strategy-walk', view: 'strategy', area: [{ sel: '#walk', up: '.group' }], right: 948, marks: [] },
  // 驗證
  { name: 'check-model', view: 'check', area: ['#modelhow', { sel: '#cal', up: '.group' }, '#sesval'], marks: [
    ['#modelhow', 'tl'], [col('#cal', 3), 'bc', -2], ['#caln', 'tl'], ['#sesval', 'tl']] },
  { name: 'check-record', view: 'check', area: ['#record'], marks: [['#recn', 'tr'], ['#reclate', 'tl'], ['#recsig', 'tl'], ['#recoff', 'tl']] },
  { name: 'check-luck', view: 'check', area: [{ sel: '#luck', up: '.group' }], right: 948, marks: [
    [col('#luck', 2), 'bc', -2], [col('#luck', 3), 'bc', -2], [col('#luck', 4), 'bc', 3]] },
  // 統計
  { name: 'stats-filter', view: 'stats/shape', area: ['#views', '#filters .in', '#subs'], marks: [
    [{ sel: '#views', sub: 'a' }, 'mr', 0], ['#mk', 'bl', 2], ['#ses', 'bl', 2], ['#tf', 'bl', 2], ['#win', 'bl', 2], ['#subs', 'bl', 2]], pad: 16 },
  { name: 'stats-phone', view: 'stats/streaks', phone: true, area: ['#views', '#filters .in', '#subs'], marks: [
    ['#filters .in', 'bc', 2], ['#subs', 'tc', 2]], pad: 10 },
  { name: 'stats-streak', view: 'stats/streaks', area: [{ sel: '#streak', up: '.group' }], marks: [
    [{ sel: '#streak .row:not(.axis):not(.few) i', nth: 5 }, 'tl', 3], [{ sel: '#streak .row:not(.axis) b', nth: 0 }, 'tr', 3],
    [{ sel: '#streak .row:not(.axis) u', nth: 2 }, 'mr', 5], [{ sel: '#streak .row:not(.axis)', nth: 0, sub: ':scope>span:last-child' }, 'tr', 2]] },
  { name: 'stats-shapes', view: 'stats/shape', area: [{ sel: '#shapes', up: '.group' }], marks: [
    ['#shapes tr[aria-selected=true]', 'tl', 0], [col('#shapes', 2), 'bc', -2], [col('#shapes', 3), 'bc', -2], ['#ctx', 'tr', 0]] },
  { name: 'stats-heat', view: 'stats/combos', area: [{ sel: '#pair', up: '.group' }], marks: [
    ['#pair', 'tl'], ['#heat button[aria-pressed=true]', 'tl', 0], ['#combo', 'tr', 0]] },
  { name: 'stats-sessions', view: 'stats/sessions', area: [{ sel: '#sest', up: '.group' }], right: 948, marks: [
    [col('#sest', 2), 'bc', -2], [col('#sest', 3), 'bc', -2], [col('#sest', 4), 'bc', -2], [col('#sest', 5), 'bc', -2]] },
  { name: 'stats-forming', view: 'stats/forming', area: [{ sel: '#inside .group', nth: 0 }], marks: [
    [{ sel: '#inside table', nth: 0, sub: 'tr>:nth-child(2)' }, 'bc', -2], [{ sel: '#inside table', nth: 0, sub: 'tr>:nth-child(3)' }, 'bc', -2]] },
  // 資料
  { name: 'data', view: 'data', area: [{ sel: '#mkts', up: '.group' }, { sel: '#cedge', up: '.group' }], right: 948, marks: [['#srcnote', 'tl'], ['#cedge', 'tl']] },
];

// runs in the page: the bounding box (document coordinates) of a target, or a string naming what is missing
function boxOf(t) {
  const d = typeof t == 'string' ? { sel: t } : t;
  let es = [...document.querySelectorAll(d.sel)];
  if (d.text) es = es.filter(e => e.textContent.includes(d.text));
  if (d.nth != null) es = es[d.nth] ? [es[d.nth]] : [];
  if (d.up) es = es.map(e => e.closest(d.up)).filter(Boolean);
  if (d.sub) es = es.flatMap(e => [...e.querySelectorAll(d.sub)]);
  const r = es.map(e => e.getBoundingClientRect()).filter(x => x.width > 0 && x.height > 0);
  if (!r.length) return 'missing or not visible: ' + JSON.stringify(d);
  return { l: Math.min(...r.map(x => x.left)) + scrollX, t: Math.min(...r.map(x => x.top)) + scrollY,
    r: Math.max(...r.map(x => x.right)) + scrollX, b: Math.max(...r.map(x => x.bottom)) + scrollY };
}
const later = t => LATER.includes(typeof t == 'string' ? t : t.sel);

async function ready(p) {
  await p.waitForFunction(() => document.querySelectorAll('#board button').length >= 40 && !document.querySelector('#board .ph'), null, { timeout: 60000 })
    .catch(() => { throw new Error('the live board did not fill in 60 s (selector #board button; is OKX reachable?)'); });
  await p.evaluate(() => document.fonts.ready);
  await p.waitForTimeout(2500);
}
async function go(p, view) {
  await p.evaluate(v => { location.hash = v; }, view);
  await p.waitForTimeout(600);
  const id = view.split('/')[0];
  const shown = await p.evaluate(id => { const s = document.getElementById(id); return !!s && !s.hidden; }, id);
  if (!shown) throw new Error(`view #${id} did not open for address #${view}`);
}

async function shoot(p, s, dpr) {
  const marks = [];
  for (const m of s.marks) {
    const b = await p.evaluate(boxOf, m[0]);
    if (typeof b == 'string') {
      if (DRAFT && later(m[0])) { console.warn(`  ${s.name}: skipped callout ${marks.length + 1} (${b})`); continue; }
      throw new Error(`${s.name}: callout ${marks.length + 1} ${b}`);
    }
    marks.push([b, m[1] || 'tl', m[2] == null ? 3 : m[2]]);
  }
  const area = [];
  for (const a of s.area) {
    const b = await p.evaluate(boxOf, a);
    if (typeof b == 'string') {
      if (DRAFT && later(a)) { console.warn(`  ${s.name}: area part skipped (${b})`); continue; }
      throw new Error(`${s.name}: area ${b}`);
    }
    area.push(b);
  }
  const pad = s.pad ?? 24;
  const clip = await p.evaluate(([marks, area, pad, right]) => {
    document.querySelectorAll('.gshot').forEach(x => x.remove());
    marks.forEach(([q, pos, g], i) => {
      const d = document.createElement('div');
      d.className = 'gshot';
      d.style.cssText = `left:${q.l - g}px;top:${q.t - g}px;width:${q.r - q.l + 2 * g}px;height:${q.b - q.t + 2 * g}px`;
      const v = pos[0] == 't' ? 'top:-19px' : pos[0] == 'b' ? 'bottom:-19px' : 'top:calc(50% - 13px)';
      const h = pos[1] == 'l' ? 'left:-19px' : pos[1] == 'c' ? 'left:calc(50% - 13px)' : 'right:-19px';
      d.innerHTML = `<b style="${v};${h}">${i + 1}</b>`;
      document.body.append(d);
    });
    const W = Math.min(innerWidth, right || Infinity);
    const x = Math.max(0, Math.min(...area.map(q => q.l)) - pad), y = Math.max(0, Math.min(...area.map(q => q.t)) - pad);
    return { x, y, width: Math.min(W, Math.max(...area.map(q => q.r)) + pad) - x, height: Math.max(...area.map(q => q.b)) + pad - y };
  }, [marks, area, pad, s.right]);
  await p.screenshot({ path: path.join(OUT, s.name + '.png'), clip, fullPage: true });
  await p.evaluate(() => document.querySelectorAll('.gshot').forEach(x => x.remove()));
  const size = [Math.round(clip.width), Math.round(clip.height)];
  console.log(`${s.name}.png ${size[0]}x${size[1]} css px (x${dpr}), ${marks.length} callouts`);
  return size;
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const todo = SHOTS.filter(s => !ONLY.length || ONLY.includes(s.name));
  const unknown = ONLY.filter(n => !SHOTS.some(s => s.name == n));
  if (unknown.length) throw new Error('unknown picture name: ' + unknown.join(', '));
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  const sizes = {};
  try {
    for (const phone of [false, true]) {
      const list = todo.filter(s => !!s.phone == phone);
      if (!list.length) continue;
      const dpr = phone ? 2 : 1.5;
      const ctx = await browser.newContext({ viewport: phone ? { width: 390, height: 844 } : { width: 1440, height: 900 }, deviceScaleFactor: dpr, colorScheme: 'dark' });
      const p = await ctx.newPage();
      const errors = [];
      p.on('pageerror', e => errors.push(e.message));
      // fixed choices so every run shows the same blocks: BTC, 15m, all data, detail on BTC 15m
      await p.addInitScript(() => {
        localStorage.setItem('ktheme', 'dark');
        localStorage.setItem('kstat3', JSON.stringify({ mk: 'BTC', ses: 'all', tf: '15m', win: 'all', pair: '15m|1h', sel: [5, 8], shp: [2, 1], lm: 'BTC', lt: '15m', lv: 'next', sub: 'streaks' }));
      });
      await p.goto(ROOT + 'index.html#live');
      await ready(p);
      // sticky bars would cover the clips; the callout style
      await p.addStyleTag({ content: '.top,.filters{position:static!important}.gshot{position:absolute;z-index:99;border:2.5px solid #f08c3a;border-radius:4px;pointer-events:none}.gshot b{position:absolute;width:26px;height:26px;border-radius:50%;background:#f08c3a;color:#17110b;font:700 15px/26px "Public Sans",sans-serif;text-align:center}' });
      for (const s of list) {
        await go(p, s.view);
        sizes[s.name] = await shoot(p, s, dpr);
      }
      if (errors.length) throw new Error('page errors: ' + errors.join(' | '));
      await ctx.close();
    }
  } finally {
    await browser.close();
  }
  // keep the <img> width/height in guide.html equal to the new pictures
  const html = path.join(OUT, '..', 'guide.html');
  if (!flag('--no-html') && fs.existsSync(html)) {
    let t = fs.readFileSync(html, 'utf8'), n = 0;
    for (const [name, [w, h]] of Object.entries(sizes)) {
      t = t.replace(new RegExp(`(<img [^>]*src="guide/${name}\\.png" )width="\\d+" height="\\d+"`, 'g'), (m, a) => { n++; return `${a}width="${w}" height="${h}"`; });
    }
    fs.writeFileSync(html, t);
    console.log(`guide.html: ${n} image sizes updated`);
  }
})().catch(e => { console.error('FAILED: ' + e.message); process.exit(1); });
