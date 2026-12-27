"""Run legend_signals.js in Node on the backtest's own bars and compare its trades with backtest.py."""
import json
import pickle
import subprocess

import numpy as np
import pandas as pd

import backtest as bt

JS = r"""
const fs=require('fs');let def;const plots={};
globalThis.indicator=d=>def=d;const id=v=>v;
globalThis.input={bool:id,int:id,float:id,select:a=>a[0]};globalThis.request={coinglass:n=>n};
globalThis.color=new Proxy({new:c=>c},{get:(o,k)=>o[k]||k});
globalThis.plot=(v,o)=>{plots[o.title]=v};globalThis.plotshape=(v,o)=>{if([...(o.text||'')].length>16)throw 'text';plots[o.title]=v};
const logs=[];globalThis.log=(...a)=>logs.push(a.join(' '));
eval(fs.readFileSync('legend_signals.js','utf8').replace('export default ',''));
const d=JSON.parse(fs.readFileSync(0,'utf8'));const f=x=>Float64Array.from(x,v=>v===null?NaN:v);
const bar={};for(const k of ['time','open','high','low','close','volume'])bar[k]=f(d[k]);
const o=x=>({close:f(x)});
const run=n=>{const c=x=>x.slice(0,n);const b={};for(const k in bar)b[k]=c(bar[k]);for(const k in plots)delete plots[k];
 def.compute({bar:b,n,info:{},inputs:{useB:true,useC:true,lines:true,anyFrame:false},data:{oi:{close:c(f(d.oi))},ratio:{close:c(f(d.lsr))},funding:{open:c(f(d.fund)),close:c(f(d.fund)).fill(NaN)},taker:{buy:c(f(d.buy)),sell:c(f(d.sell))}}});
 const at=t=>[...plots[t]].flatMap((v,i)=>v===1?[b.time[i]]:[]);
 return {'B long':at('B 做多進場'),'B short':at('B 做空進場'),'C long':at('C 做多進場')}};
const n=bar.time.length,full=run(n),tail=logs.slice();
// repaint check: marks seen when the chart ended at an earlier bar must all still be there, and none may be added later
let moved=0,cuts=0;for(let m=2000;m<n;m+=97){const p=run(m);cuts++;for(const k in p){const a=p[k].join(),b=full[k].filter(t=>t<=bar.time[m-1]).join();if(a!==b)moved++}}
console.log(JSON.stringify({full,moved,cuts,tail}));
"""

cells = pickle.loads((bt.DATA / "cells.pkl").read_bytes())
start = pd.Timestamp("2022-02-15").value // 10**6
bad = total = 0
for coin in bt.COINS:
    b, *_ = bt.load(coin, 4)
    d = {k: [None if not np.isfinite(x) else float(x) for x in b[c]] for k, c in dict(
        time="t", open="open", high="high", low="low", close="close", volume="vol", oi="oi", lsr="lsr", fund="fund", buy="buy", sell="sell").items()}
    r = subprocess.run(["node", "-e", JS], input=json.dumps(d), capture_output=True, text=True, encoding="utf-8", check=True)
    r = json.loads(r.stdout)
    # the script runs B long and B short as one position, the backtest as two: compare each B mark with the signals
    sig = bt.signals(b)
    t = b.t.to_numpy()
    for name, s in (("B long", sig["B"][0]), ("B short", sig["B"][1])):
        allowed = set(t[1:][s[:-1]])
        extra = [x for x in r["full"][name] if x not in allowed]
        py = cells[f"{name} 4h X2"]
        same = len(set(py[py.coin == coin].t) & set(r["full"][name]))
        print(coin, name, "marks", len(r["full"][name]), "without a signal", len(extra), "| backtest trades", (py.coin == coin).sum(), "same entry", same)
        bad += len(extra)
        total += len(r["full"][name])
    py = cells["C long 4h X1"]
    py, js = set(py[(py.coin == coin) & (py.t >= start)].t), {x for x in r["full"]["C long"] if x >= start}
    print(coin, "C long marks", len(js), "backtest", len(py), "different", len(py ^ js), "| repaint", r["moved"], "of", r["cuts"], "cuts")
    bad += len(py ^ js) + r["moved"]
    total += len(js)
    if coin == "BTCUSDT":
        print("\n".join(r["tail"]))
        recent = t[-1000]
        for name, s in (("B long", "B long 4h X2"), ("B short", "B short 4h X2"), ("C long", "C long 4h X1")):
            print(name, [str(pd.Timestamp(x, unit="ms") + pd.Timedelta(hours=8))[:16] for x in r["full"][name] if x >= recent])
print("compared", total, "marks, problems", bad)
raise SystemExit(bool(bad) or total < 100)
