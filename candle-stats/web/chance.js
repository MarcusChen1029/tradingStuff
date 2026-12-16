/* The model's chance of green for one candle, put together the way record.py writes it down
   (record.predictions): the colours, shapes and sizes of the candles closed by T (K.state, K.features)
   plus the numeric inputs of the model's blocks (K.numeric) for the candle that opens at `next`.
   Pure: the page loads it after core.js, and node can require it for the replay check. */
(root => {
const K = typeof module != 'undefined' ? require('./core.js') : root.KCore;

/* s: newest closed candle of each timeframe; f: the pattern inputs (null: too little history);
   x: the numeric inputs; known: every numeric input is a real number */
function inputs(fr, tf, T, next, kind, md) {
  const s = K.state(fr, T), f = K.features(s, tf), x = K.numeric(fr, tf, T, next, kind, md.blocks || []);
  return { s, f, x, known: x.every(Number.isFinite) };
}
/* The model's chance, or null when it cannot be used: too little history, an input still unknown,
   or a period model that had too few rows to be fitted (no b0) */
function chance(md, c) {
  return c.f && c.known && md.b0 != null ? K.predict(md, c.f, c.x) : null;
}

const api = { inputs, chance };
if (typeof module != 'undefined') module.exports = api; else root.KChance = api;
})(this);
