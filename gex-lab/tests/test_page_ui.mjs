// Checks the page's game-UI helpers (wallPos, edgeFrac, rankOrder) taken straight from web/app.js.
// Run: node tests/test_page_ui.mjs
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../web/app.js", import.meta.url), "utf8").replace(/\r\n/g, "\n"); // checkouts may use CRLF
const grab = (re, what) => { const m = src.match(re); if (!m) throw new Error(`could not find ${what} in app.js`); return m[0]; };
const code = [
  grab(/function wallPos\([\s\S]*?\n  \}\n/, "wallPos"),
  grab(/function edgeFrac\([\s\S]*?\n  \}\n/, "edgeFrac"),
  grab(/function rankOrder\([\s\S]*?\n  \}\n/, "rankOrder"),
  grab(/function splitNum\([\s\S]*?\n  \}\n/, "splitNum"),
  grab(/function hpBar\([\s\S]*?\n  \}\n/, "hpBar"),
].join("\n");
const F = { isNum: (v) => v !== null && v !== "" && v !== undefined && Number.isFinite(+v) };
const { wallPos, edgeFrac, rankOrder, splitNum, hpBar } = new Function("F", code + "\nreturn { wallPos, edgeFrac, rankOrder, splitNum, hpBar };")(F);

let pass = 0, fail = 0;
const ok = (name, cond, got) => { cond ? pass++ : fail++; console.log(`${cond ? "PASS" : "FAIL"} ${name}${cond ? "" : ` got ${JSON.stringify(got)}`}`); };

ok("spot halfway between walls -> 0.5", wallPos({ spot: 105, put_wall: 100, call_wall: 110 }) === 0.5, wallPos({ spot: 105, put_wall: 100, call_wall: 110 }));
ok("above the call wall clamps to 1", wallPos({ spot: 120, put_wall: 100, call_wall: 110 }) === 1);
ok("below the put wall clamps to 0", wallPos({ spot: 90, put_wall: 100, call_wall: 110 }) === 0);
ok("missing put wall -> null", wallPos({ spot: 1, put_wall: null, call_wall: 5 }) === null);
ok("call == put -> null", wallPos({ spot: 5, put_wall: 5, call_wall: 5 }) === null);
ok("call < put -> null", wallPos({ spot: 5, put_wall: 6, call_wall: 4 }) === null);
ok("no levels -> null", wallPos(null) === null);

ok("edge 0.02 of max 0.04 -> 0.5", edgeFrac(0.02, 0.04) === 0.5, edgeFrac(0.02, 0.04));
ok("negative edge uses its size", edgeFrac(-0.02, 0.04) === 0.5);
ok("edge over max clamps to 1", edgeFrac(0.1, 0.04) === 1);
ok("NaN edge -> 0", edgeFrac(NaN, 1) === 0);
ok("max 0 -> 0", edgeFrac(1, 0) === 0);
ok("null edge -> 0", edgeFrac(null, 1) === 0);

{
  const r = rankOrder([{ id: "a", r: 1 }, { id: "b", r: 3 }, { id: "c", r: NaN }, { id: "d", r: null }], "r");
  ok("rank by value, highest first", r.get("b") === 1 && r.get("a") === 2, [...r]);
  ok("non-numbers get no rank", !r.has("c") && !r.has("d"), [...r]);
  const t = rankOrder([{ id: "a", r: 0 }, { id: "b", r: 0.00004 }, { id: "c", r: -0.01 }], "r", 1e-4);
  ok("values equal at the shown precision share a rank", t.get("a") === 1 && t.get("b") === 1 && t.get("c") === 3, [...t]);
  const u = rankOrder([{ id: "a", r: 0.02 }, { id: "b", r: 0.01 }], "r", 1e-4);
  ok("distinct values at the shown precision rank apart", u.get("a") === 1 && u.get("b") === 2, [...u]);
  const e = rankOrder([], "r");
  ok("empty list -> empty map", e.size === 0);
}

{
  const a = splitNum("$97,650.57");
  ok("splitNum dollars", a && a.pre === "$" && a.n === 97650.57 && a.dec === 2 && a.post === "", a);
  const b = splitNum("\u22122.35%");
  ok("splitNum unicode minus percent", b && b.n === -2.35 && b.dec === 2 && b.post === "%" && b.pre === "", b);
  const c = splitNum("+0.61 pp");
  ok("splitNum plus sign kept as prefix", c && c.pre === "+" && c.n === 0.61 && c.post === " pp", c);
  ok("splitNum no number -> null", splitNum("\u2014") === null);
  ok("splitNum format back", splitNum("$1,234.50").fmt(1234.5) === "$1,234.50", splitNum("$1,234.50").fmt(1234.5));
  ok("splitNum format negative with unicode minus", splitNum("\u22122.35%").fmt(-1.2) === "\u22121.20%", splitNum("\u22122.35%").fmt(-1.2));
}

{
  ok("hp bar for a missing return is empty (no fill)", !hpBar(null, 0.02).includes("<i") && !hpBar(NaN, 0.02).includes("<i"), hpBar(null, 0.02));
  ok("hp bar for zero return fills to the start mark", /width:50\.0%/.test(hpBar(0, 0.02)), hpBar(0, 0.02));
  ok("hp bar for the biggest loss is empty and red", /class="down"[^>]*width:0\.0%/.test(hpBar(-0.02, 0.02)), hpBar(-0.02, 0.02));
}

console.log(`${pass}/${pass + fail} passed`);
if (fail) process.exit(1);
