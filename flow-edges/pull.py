"""Copies the StrategyTune answers out of a session log into quotes.json. Run: python pull.py <session.jsonl>"""
import json
import sys
from pathlib import Path

asked, out = {}, {}
for line in open(sys.argv[1], encoding="utf-8"):
    if "run_backtest" not in line and "tool_result" not in line:
        continue
    c = (json.loads(line).get("message") or {}).get("content")
    for b in c if isinstance(c, list) else []:
        if b.get("type") == "tool_use" and b["name"].endswith("run_backtest") and b["input"].get("script_id") == "tle3ntpji5gt92blc6p25iz4":
            asked[b["id"]] = b["input"]
        if b.get("type") == "tool_result" and b.get("tool_use_id") in asked:
            x = b["content"]
            x = json.loads(x if isinstance(x, str) else x[0]["text"])
            s, a = ((x.get("result") or {}).get("stats") or {}).get("customStats"), asked[b["tool_use_id"]]
            if s and not any(len(v) == 250 and v[2:5].isalnum() and "." not in v for v in s.values()):      # leaves out the first try, which had another format
                k = (a["ticker"], a["data_provider"], a["start"])
                out[k] = dict(ticker=k[0], provider=k[1], start=k[2], run=x["runId"], stats=s)
out = [out[k] for k in sorted(out)]
Path(__file__).with_name("quotes.json").write_text(json.dumps(out, indent=0), encoding="utf-8")
print(len(asked), "runs asked,", len(out), "kept")
