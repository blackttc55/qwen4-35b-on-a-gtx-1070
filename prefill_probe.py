#!/usr/bin/env python3
"""Prefill probe: how fast does each card eat a long prompt, and how far up the
context can it go with the expert cache still intact?

usage: prefill_probe.py <cfg.json> <label> <tokens...>
"""
import json, os, re, signal, subprocess, sys, time, urllib.request

sys.path.insert(0, "/home/syndicatez790/Projects/llama1070")
PY = os.path.expanduser("~/.local/share/strata-qwen/venv/bin/python")
TERM = os.path.expanduser("~/Projects/Strata-0.2.29/terminal")
PF = os.path.expanduser("~/Projects/Strata-build/pf.py")
PORT = int(os.environ.get("PROBE_PORT", "8092"))
OUT = "/var/tmp/logs-p100/prefill.jsonl"

cfg_path, label = sys.argv[1], sys.argv[2]
sizes = [int(x) for x in sys.argv[3:]] or [8000]

subprocess.run(["fuser", "-k", f"{PORT}/tcp"], capture_output=True)
time.sleep(1)
logf = open("/var/tmp/logs-p100/prefill-serve.log", "ab")
p = subprocess.Popen([PY, "-m", "serve.server", "--engine", "strata", "--config", cfg_path,
                      "--host", "127.0.0.1", "--port", str(PORT), "--offline", "--no-api-key"],
                     cwd=TERM, stdout=logf, stderr=logf, start_new_session=True)
ok = False
for _ in range(40):
    time.sleep(3)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2) as r:
            if json.load(r).get("loaded"):
                ok = True
                break
    except Exception:
        pass
if not ok:
    print("engine never loaded")
    p.kill()
    sys.exit(1)

gpu = subprocess.run(["nvidia-smi", "--query-gpu=index,memory.used,memory.free,temperature.gpu",
                      "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout.strip()
print(f"loaded: {gpu}")

env = dict(os.environ, PORT=str(PORT))
for n in sizes:
    r = subprocess.run([PY, PF, str(n), f"{label}-{n}"], capture_output=True, text=True, env=env)
    line = (r.stdout or r.stderr).strip().splitlines()[-1] if (r.stdout or r.stderr) else "no output"
    print(line, flush=True)
    m = re.search(r"prefill ([\d.]+) tok/s over ([\d.]+) tokens", line)
    if m:
        with open(OUT, "a") as f:
            f.write(json.dumps(dict(card=label, asked=n, tok_s=float(m.group(1)),
                                    tokens=int(float(m.group(2))))) + "\n")

try:
    os.killpg(os.getpgid(p.pid), signal.SIGTERM)
except Exception:
    pass
time.sleep(3)
subprocess.run(["fuser", "-k", f"{PORT}/tcp"], capture_output=True)
print("done")
