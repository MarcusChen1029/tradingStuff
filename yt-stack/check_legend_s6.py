"""Run legend_s6.js on the backtest's own bars: same entries as crypto.py, and no mark moves when the chart ends earlier."""
import json, subprocess
import numpy as np, pandas as pd
import crypto as C
JS = r"""
const fs=require('fs');let def;const plots={};globalThis.indicator=d=>def=d;globalThis.input={bool:v=>v};globalThis.request={coinglass:n=>n};
globalThis.color={};globalThis.plot=(v,o)=>{plots[o.title]=v};globalThis.plotshape=(v,o)=>{plots[o.title]=v};let logs=[];globalThis.log=x=>logs.push(x);
eval(fs.readFileSync('legend_s6.js','utf8').replace('export default ',''));
const d=JSON.parse(fs.readFileSync(0,'utf8'));for(const k in d)d[k]=Float64Array.from(d[k],v=>v===null?NaN:v);
const run=n=>{logs=[];const bar={};for(const k of ['time','open','high','low','close'])bar[k]=d[k].slice(0,n);
 def.compute({bar,n,inputs:{lines:true},data:{ratio:{close:d.lsr.slice(0,n)}}});
 return ['做多進場','出場'].map(t=>[...plots[t]].flatMap((v,i)=>v===1?[d.time[i]]:[]))};
const n=d.time.length,full=run(n),tail=logs;let moved=0,cuts=0;
for(let m=900;m<n;m+=199){cuts++;run(m).forEach((a,j)=>{if(a.join()!==full[j].filter(t=>t<=d.time[m-1]).join())moved++})}
console.log(JSON.stringify({buy:full[0],moved,cuts,tail}));"""
bad = 0
for coin in C.OLD:
    b, _ = C.bars(coin, 4)
    d = {k: [None if not np.isfinite(x) else float(x) for x in b[c]] for k, c in dict(time="t", open="open", high="high", low="low", close="close", lsr="lsr").items()}
    r = json.loads(subprocess.run(["node", "-e", JS], input=json.dumps(d), capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    s = C.START.value // 10**6
    js = {x for x in r["buy"] if x >= s}
    py = {int(t[0].value // 10**6) if t[0].unit == "ns" else int(t[0].timestamp() * 1000) for t in C.one(coin)[2]["S6+O2"]}
    bad += len(js ^ py) + r["moved"]
    print(coin, "marks", len(js), "backtest", len(py), "different", len(js ^ py), "| repaint", r["moved"], "of", r["cuts"], "|", r["tail"][-1])
print("problems", bad)
