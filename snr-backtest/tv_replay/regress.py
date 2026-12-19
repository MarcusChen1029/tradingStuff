"""Run state.py at fixed decision times and compare with the saved outputs (save once with --save)."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TIMES = ["2026-10-27 09:00", "2026-10-28 13:00", "2026-10-30 08:00", "2026-10-30 17:00", "2026-10-30 22:15",
         "2026-11-04 08:30", "2026-11-04 09:15", "2026-11-04 09:30", "2026-11-04 09:45", "2026-11-04 11:00",
         "2026-11-04 12:00"]
SAVED = HERE / "regress.json"


def run(t):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    out = subprocess.run([sys.executable, str(HERE / "state.py"), "--at", t], capture_output=True, text=True,
                         encoding="utf-8", env=env)
    # warnings about data (lines starting with "!!") are left out: they are expected to change
    return "\n".join(x for x in (out.stdout + out.stderr).splitlines() if not x.startswith("!!"))


def main():
    now = {t: run(t) for t in TIMES}
    if "--save" in sys.argv:
        SAVED.write_text(json.dumps(now, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"saved {len(now)} outputs")
        return
    old = json.loads(SAVED.read_text(encoding="utf-8"))
    bad = 0
    for t in TIMES:
        same = old.get(t) == now[t]
        bad += not same
        print(f"{t}  {'same' if same else 'CHANGED'}  {hashlib.md5(now[t].encode()).hexdigest()[:8]}")
        if not same:
            print("  before:", old.get(t))
            print("  after: ", now[t])
    print(f"{len(TIMES) - bad} same, {bad} changed")


if __name__ == "__main__":
    main()
