#!/usr/bin/env node
/* Regenerates every picture of web/guide.html.

   node tools/guide_shots.js --dir <web folder> [--data <folder>] [--cloud] [--only name,name] [--out dir] [--no-html]
   node tools/guide_shots.js <base-url> [--only name,name] [--out dir] [--no-html]

   --dir       serve the page straight from this folder (no web server needed); the page loads under
               http://candle.test/ inside the browser only
   --data      take stats.js, bars.js, record.js and version.js from this folder instead (default: --dir)
   --cloud     show the page as the copy on GitHub Pages (stats.js read as "cloud": true); the guide's pictures are
               taken this way, because most readers open the public copy
   <base-url>  or: where web/ is served, e.g. http://127.0.0.1:5197/ (python -m http.server 5197 in web/)
   --only      make only these pictures (names as in SHOTS below)
   --out       folder for the PNGs (default: web/guide next to this script's folder)
   --no-html   do not rewrite the width/height attributes of the <img> tags in web/guide.html

   Needs playwright-core and Google Chrome (channel "chrome"). playwright-core is not a dependency of the
   project: install it outside the repo (npm install --prefix "%TEMP%\pw" playwright-core) and point NODE_PATH
   at that node_modules folder (see README). The web font host is never asked: the pictures use the fallback fonts
   the page names, so a run does not depend on it.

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
const DIR = val('--dir') && path.resolve(val('--dir'));
const DATA = val('--data') ? path.resolve(val('--data')) : DIR;
const URL0 = args.find(a => /^https?:\/\//.test(a));
if (!DIR && !URL0) {
  console.error('usage: node tools/guide_shots.js --dir <web folder> [--data dir] [--cloud] [--only a,b] [--out dir] [--no-html]');
  process.exit(2);
}
const ROOT = DIR ? 'http://candle.test/' : URL0.endsWith('/') ? URL0 : URL0 + '/';
const OUT = path.resolve(val('--out') || path.join(__dirname, '..', 'web', 'guide'));
const ONLY = (val('--only') || '').split(',').filter(Boolean);
const CLOUD = flag('--cloud');

/* A target is a CSS selector string, or {sel, text, nth, up, sub}:
   text = keep elements whose text contains it; nth = keep only that one (0-based);
   up = replace each by its closest ancestor matching up; sub = then select inside each. */
/* A mark is [target, badge position, gap]: position two letters, t/m/b then l/c/r (default tl).
   A shot's right = the clip's right edge at most this many css px from the page's left edge (default: the window).
   pre = steps done before the picture, in order: {click: css}, {open: css of <details>}, {to: css, y} (scroll it
   to y px below the top of the window, default 70), {wait: ms}. screen = take the window as it is (the first screen, or a box that sits at
   the bottom of a phone screen) instead of a clip of the whole page. */
const col = (table, n) => `${table} tr>:nth-child(${n})`;
// the first board cell that shows a model estimate (「暫」) and an opening prediction under it
const cell = sub => ({ sel: '#board button:has(i.tag):has(small span)', nth: 0, sub });
const SHOTS = [
  // 1 即時
  { name: 'live-top', view: 'live', area: ['#title', '#intro', '#day'], marks: [
    ['#what', 'tl'], ['#nowrows', 'tl'], ['#nowstrip .state', 'bl'], ['#trustbox', 'tr'], ['#day', 'bl']] },
  { name: 'live-board', view: 'live', area: [{ sel: '#board', up: '.card' }], marks: [
    ['#lv', 'tl'], ['#key', 'tl'], [cell('b'), 'tr', 2], [cell('small'), 'mr', 2], [cell('.tilt'), 'br', 3],
    [{ sel: '#board button', text: '休市', nth: 0 }, 'tr', 1], [{ sel: '#boardcard .foot' }, 'bl', 2]] },
  { name: 'live-detail', view: 'live', area: ['#side'], marks: [
    ['#sidelead', 'tr'], [{ sel: '#detail .three', nth: 0 }, 'tr'], [{ sel: '#detail .three', nth: 1 }, 'tr'],
    [{ sel: '#detail .three', nth: 2 }, 'tr'], ['#chart', 'bl', -6]] },
  // 2 驗證
  { name: 'check-top', view: 'check', area: ['#title', { sel: '#check > .lead' }, { sel: '#find', up: '.group' }, '#ratesg'], right: 948, marks: [
    [{ sel: '#check > .lead' }, 'tr'], ['#find', 'tr'], [{ sel: '#rates tbody tr', nth: 0 }, 'tl', 2], ['#ratesg .read', 'mr', 2]] },
  { name: 'check-sesval', view: 'check', area: ['#sesval'], right: 1080, marks: [
    ['#sesval .read', 'tr'], [{ sel: '#sesval table.sesv', nth: 0, sub: 'tr>:nth-child(3)' }, 'bc', -2],
    [{ sel: '#sesval table.sesv', nth: 0, sub: 'tr>:nth-child(5)' }, 'bc', -2], [{ sel: '#sesval table.sesv tbody tr:last-child' }, 'bl', 2]] },
  { name: 'check-record', view: 'check', area: ['#record'], marks: [
    ['#recsum', 'tr'], ['#reclate', 'tr'], ['#recpick', 'tr'], ['#recsig', 'tr'], ['#recoff', 'tr'], [{ sel: '#recbody > details' }, 'tr', 2]] },
  // 3 策略
  { name: 'strategy-top', view: 'strategy', area: ['#title', '#stratverdict', '#stratspan', '#stratsum', { sel: '#strategy > p.note', nth: 1 }], right: 960, marks: [
    ['#stratverdict', 'tl'], ['#stratsum', 'tl'], [{ sel: '#strategy > p.note', nth: 1 }, 'bl', 2]] },
  { name: 'strategy-rows', view: 'strategy', area: [{ sel: '#stratbt > h2', nth: 0 }, '#stcost', { sel: '#stratbt > .group', nth: 0 }], marks: [
    ['#stcost', 'tl'], [{ sel: '#stratbt .stseg', sub: 'button' }, 'tr', 2], [{ sel: '#stratbt .two table tbody tr', nth: 0 }, 'tl', 2], ['#stpanel', 'tr']] },
  // 4 統計
  { name: 'stats-top', view: 'stats/streaks', area: ['#filters .in', '#title', { sel: '#stats > .lead', nth: 0 }, '#scope', '#statread', '#subs'], marks: [
    ['#filters .slot', 'bl', 2], ['#scope', 'tr'], ['#statread', 'tr'], [{ sel: '#subs', sub: 'a' }, 'tr', 2]], pad: 9 },
  { name: 'stats-streak', view: 'stats/streaks', area: [{ sel: '#streak', up: '.group' }], right: 960, marks: [
    [{ sel: '#streak .row:not(.axis):not(.few) i', nth: 5 }, 'tl', 3], [{ sel: '#streak .row:not(.axis) b', nth: 0 }, 'tr', 3],
    [{ sel: '#streak .row:not(.axis) u', nth: 2 }, 'mr', 5], [{ sel: '#streak .row:not(.axis)', nth: 0, sub: ':scope>span:last-child' }, 'tr', 2]] },
  // 5 資料
  { name: 'data-top', view: 'data', area: ['#title', { sel: '#data > .lead' }, '#upd ul', '#gloss h2', '#gloss .lead', { sel: '#glosslist dd', nth: 3 }], right: 960, pad: 12, marks: [
    ['#upd ul', 'tr'], ['#gloss .lead', 'tr'], [{ sel: '#glosslist dd', nth: 0 }, 'tr', 3]] },
  // phone, 390 wide
  { name: 'phone-first', view: 'live', phone: true, screen: true, marks: [
    ['#views', 'bl', 1], ['#what summary', 'tr', 2], ['#whattrust', 'tr', 2], ['#routeline', 'tr', 2]] },
  { name: 'phone-board', view: 'live', phone: true, area: [{ sel: '#board', up: '.card' }], marks: [
    ['#lv', 'tl'], [cell(), 'tr', 1], [{ sel: '#board button', text: '休市', nth: 0 }, 'tr', 1]], pad: 10 },
  { name: 'phone-term', view: 'live', phone: true, screen: true, pre: [{ to: '#key', y: 240 }, { click: '#key button.term[data-term=pass]' }, { wait: 700 }], marks: [
    ['#key button.term[data-term=pass]', 'tr', 2], ['#tip', 'tc', 2]] },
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

async function ready(p) {
  await p.waitForFunction(() => document.querySelectorAll('#board button').length >= 40 && !document.querySelector('#board .ph'), null, { timeout: 60000 })
    .catch(() => { throw new Error('the live board did not fill in 60 s (selector #board button; is OKX reachable?)'); });
  await p.evaluate(() => document.fonts.ready);
  await p.waitForTimeout(2500);
}
async function go(p, view) {
  await p.evaluate(v => { location.hash = v; }, view);
  await p.waitForTimeout(600);
  await p.evaluate(() => scrollTo(0, 0));
  const id = view.split('/')[0];
  const shown = await p.evaluate(id => { const s = document.getElementById(id); return !!s && !s.hidden; }, id);
  if (!shown) throw new Error(`view #${id} did not open for address #${view}`);
}
async function prep(p, s) {
  for (const st of s.pre || []) {
    if (st.wait) { await p.waitForTimeout(st.wait); continue; }
    const ok = await p.evaluate(st => {
      if (st.open) { document.querySelectorAll(st.open).forEach(d => { d.open = true; }); return true; }
      const e = document.querySelector(st.click || st.to);
      if (!e) return false;
      if (st.to) { scrollTo(0, e.getBoundingClientRect().top + scrollY - (st.y || 70)); return true; }
      e.click();
      return true;
    }, st);
    if (!ok) throw new Error(`${s.name}: step ${JSON.stringify(st)} found nothing`);
    await p.waitForTimeout(400);
  }
}

async function shoot(p, s, dpr) {
  await prep(p, s);
  const marks = [];
  for (const m of s.marks) {
    const b = await p.evaluate(boxOf, m[0]);
    if (typeof b == 'string') throw new Error(`${s.name}: callout ${marks.length + 1} ${b}`);
    marks.push([b, m[1] || 'tl', m[2] == null ? 3 : m[2]]);
  }
  const area = [];
  for (const a of s.area || []) {
    const b = await p.evaluate(boxOf, a);
    if (typeof b == 'string') throw new Error(`${s.name}: area ${b}`);
    area.push(b);
  }
  const pad = s.pad ?? 24;
  const clip = await p.evaluate(([marks, area, pad, right, screen]) => {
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
    if (screen) return null;
    const W = Math.min(innerWidth, right || Infinity);
    const x = Math.max(0, Math.min(...area.map(q => q.l)) - pad), y = Math.max(0, Math.min(...area.map(q => q.t)) - pad);
    return { x, y, width: Math.min(W, Math.max(...area.map(q => q.r)) + pad) - x, height: Math.max(...area.map(q => q.b)) + pad - y };
  }, [marks, area, pad, s.right, !!s.screen]);
  const file = path.join(OUT, s.name + '.png');
  if (s.screen) await p.screenshot({ path: file });
  else await p.screenshot({ path: file, clip, fullPage: true });
  await p.evaluate(() => document.querySelectorAll('.gshot').forEach(x => x.remove()));
  const vp = p.viewportSize();
  const size = s.screen ? [vp.width, vp.height] : [Math.round(clip.width), Math.round(clip.height)];
  console.log(`${s.name}.png ${size[0]}x${size[1]} css px (x${dpr}), ${marks.length} callouts`);
  return size;
}

async function serve(ctx) {
  // fonts are never asked for: a run must not wait on the font host
  await ctx.route(/fonts\.(googleapis|gstatic)\.com/, r => r.abort());
  if (!DIR) return;
  const DF = ['stats.js', 'bars.js', 'record.js', 'version.js'];
  await ctx.route(ROOT + '**', route => {
    const u = decodeURIComponent(new URL(route.request().url()).pathname);
    const name = path.basename(u == '/' ? 'index.html' : u);
    const file = path.join(DF.includes(name) ? DATA : DIR, u == '/' ? 'index.html' : u);
    if (!fs.existsSync(file)) return route.fulfill({ status: 404, body: 'not found' });
    if (CLOUD && name == 'stats.js') {
      const text = fs.readFileSync(file, 'utf8'), head = 'window.KSTATS={';
      return route.fulfill({ contentType: 'text/javascript; charset=utf-8', body: text.includes('"cloud":true') ? text : head + '"cloud":true,' + text.slice(head.length) });
    }
    return route.fulfill({ path: file });
  });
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
      for (const s of list) {
        // a fresh load per picture, so a click or an open box of one picture never shows in the next
        const ctx = await browser.newContext({ viewport: phone ? { width: 390, height: 844 } : { width: 1440, height: 900 }, deviceScaleFactor: dpr,
          isMobile: phone, hasTouch: phone, colorScheme: 'dark', locale: 'zh-TW', timezoneId: 'Asia/Taipei' });
        await serve(ctx);
        const p = await ctx.newPage();
        const errors = [];
        p.on('pageerror', e => errors.push(e.message));
        // fixed choices so every run shows the same blocks: 10 標的合計 on 統計, 1 小時, all data, detail on BTC 1h; all tabs seen
        await p.addInitScript(() => {
          localStorage.setItem('ktheme', 'dark');
          localStorage.setItem('kstat3', JSON.stringify({ mk: 'ALL', ses: 'all', tf: '1h', win: 'all', pair: '15m|1h', sel: [5, 8], shp: [2, 1], lm: 'BTC', lt: '1h', lv: 'next', sub: 'streaks' }));
        });
        await p.goto(ROOT + 'index.html#live');
        await ready(p);
        // sticky bars would cover the clips; the callout style
        await p.addStyleTag({ content: (s.screen ? '' : '.top,.filters{position:static!important}') + '.gshot{position:absolute;z-index:99;border:2.5px solid #f08c3a;border-radius:4px;pointer-events:none}.gshot b{position:absolute;width:26px;height:26px;border-radius:50%;background:#f08c3a;color:#17110b;font:700 15px/26px "Public Sans",sans-serif;text-align:center}' });
        await go(p, s.view);
        sizes[s.name] = await shoot(p, s, dpr);
        if (errors.length) throw new Error(s.name + ': page errors: ' + errors.join(' | '));
        await ctx.close();
      }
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
