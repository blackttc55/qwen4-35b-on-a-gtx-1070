#!/usr/bin/env python3
"""Quant sweep on the GTX 1070 (8 GB, sm_61, display card).

The dominant knob on this card is expert RESIDENCY, so the sweep ramps the
expert cache up until VRAM headroom hits ~350 MiB (measured safe floor: 330 MiB
ran 10/10 clean on 12-08), then varies --pcie-frac and STRATA_Q8_SM60 at the
winning cache size.  One engine per arm; 8 reps/prompt, warm mean of 7.

usage: sweep_1070.py <tier> [...]
  tiers come from ~/Downloads/qwen4-sweep/quants.json
results: /var/tmp/logs-1070/sweep-results.jsonl  (append, one line per arm)
         /var/tmp/logs-1070/sweep-best.jsonl     (append, one line per tier)
log:     /var/tmp/logs-1070/sweep.log
"""
import json, os, re, signal, subprocess, sys, time, urllib.request

BASE = os.path.expanduser("~/.local/share/strata-qwen")
PY = f"{BASE}/venv/bin/python"
TERM = os.path.expanduser("~/Projects/Strata-0.2.28/terminal")
BENCH = os.path.expanduser("~/Projects/llama1070/bench_strata_n.py")
LOG = "/var/tmp/logs-1070/sweep.log"
RES = "/var/tmp/logs-1070/sweep-results.jsonl"
BEST = "/var/tmp/logs-1070/sweep-best.jsonl"
PORT = 8091
REPS = 6
VRAM_FLOOR = 350          # MiB; below this the driver starts demoting VRAM
VRAM_TARGET = 600         # stop ramping a bit above the floor so the run is repeatable

def say(*a):
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {' '.join(str(x) for x in a)}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")

def gpu():
    out = subprocess.run(
        ["nvidia-smi", "--query-gpu=memory.used,memory.free,temperature.gpu,clocks.sm,power.draw",
         "--format=csv,noheader,nounits", "-i", "0"], capture_output=True, text=True).stdout.strip()
    u, f, t, s, p = [x.strip() for x in out.split(",")]
    return dict(used=int(u), free=int(f), temp=int(t), sm=int(s), pw=p)

def health():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2) as r:
            return json.load(r)
    except Exception:
        return None

def start_engine(cfg_path):
    subprocess.run(["fuser", "-k", f"{PORT}/tcp"], capture_output=True)
    time.sleep(1)
    logf = open("/var/tmp/logs-1070/sweep-serve.log", "ab")
    p = subprocess.Popen(
        [PY, "-m", "serve.server", "--engine", "strata", "--config", cfg_path,
         "--host", "127.0.0.1", "--port", str(PORT), "--offline", "--no-api-key"],
        cwd=TERM, stdout=logf, stderr=logf, start_new_session=True)
    for _ in range(40):
        time.sleep(3)
        if health():
            return p
    p.kill()
    return None

def stop_engine(p):
    try:
        os.killpg(os.getpgid(p.pid), signal.SIGTERM)
    except Exception:
        pass
    time.sleep(3)
    subprocess.run(["fuser", "-k", f"{PORT}/tcp"], capture_output=True)
    time.sleep(1)

def bench(label, reps=REPS):
    out = subprocess.run([PY, BENCH, label, str(reps)], capture_output=True, text=True).stdout
    chat = code = acc = None
    for line in out.splitlines():
        m = re.search(r"WARM MEAN chat ([\d.]+) code ([\d.]+)", line)
        if m:
            chat, code = float(m.group(1)), float(m.group(2))
        m = re.search(r"\| chat: .*acc ([\d.]+)%", line)
        if m:
            acc = float(m.group(1))
    return chat, code, acc

def cache_hit():
    """last reported engine-side expert hit rate, from the serve log"""
    try:
        txt = open("/var/tmp/logs-1070/sweep-serve.log", errors="ignore").read()[-40000:]
        hits = re.findall(r"expert cache ([\d.]+)% hit", txt)
        return float(hits[-1]) if hits else None
    except Exception:
        return None

def make_cfg(tier, q, cache, pcie, q8):
    cfg = json.load(open(f"{BASE}/strata-qwen-1070-iq2xs-tunedab.json"))
    cfg["model_name"] = q["model_name"]
    cfg["model"] = q["trunk"]
    cfg["tokenizer"] = f"{BASE}/{q['pack']}/tokenizer"
    cfg["log"] = f"{BASE}/engine-1070-{tier}.log"
    cfg["env"]["STRATA_Q8_SM60"] = "1" if q8 else "0"
    a = cfg["args"]
    def setarg(flag, val):
        if flag in a:
            a[a.index(flag) + 1] = str(val)
        else:
            a.extend([flag, str(val)])
    for flag, val in (("--pack", f"{BASE}/{q['pack']}"), ("--native", q["trunk"]),
                      ("--native-dense-gguf", q["trunk"]), ("--ple-gguf", q["ple"]),
                      ("--expert-cache", cache), ("--pcie-frac", pcie)):
        setarg(flag, val)
    path = f"{BASE}/strata-qwen-1070-{tier}-sweep.json"
    json.dump(cfg, open(path, "w"), indent=1)
    return path

def run_arm(tier, q, cache, pcie, q8):
    label = f"{tier}-c{cache}-p{pcie}-q{q8}"
    cfg = make_cfg(tier, q, cache, pcie, q8)
    say(f"--- arm {label}")
    p = start_engine(cfg)
    if p is None:
        say(f"    LOAD FAILED for {label}")
        return dict(tier=tier, label=label, cache=cache, pcie=pcie, q8=q8, ok=False)
    g = gpu()
    say(f"    loaded: vram used {g['used']} free {g['free']} temp {g['temp']}")
    chat, code, acc = bench(label)
    hit = cache_hit()
    g2 = gpu()
    stop_engine(p)
    rec = dict(tier=tier, label=label, cache=cache, pcie=pcie, q8=q8, ok=chat is not None,
               free_at_load=g["free"], chat=chat, code=code, acc=acc, hit=hit,
               temp_peak=g2["temp"], sm=g2["sm"])
    say(f"    result: chat {chat} code {code} acc {acc} hit {hit} free {g['free']}")
    with open(RES, "a") as f:
        f.write(json.dumps(rec) + "\n")
    return rec

def score(r):
    return (r["chat"] or 0) + (r["code"] or 0)

def main():
    quants = json.load(open(os.path.expanduser("~/Downloads/qwen4-sweep/quants.json")))
    for tier in sys.argv[1:]:
        q = quants[tier]
        say(f"=== sweep {tier} start (1070 free {gpu()['free']} MiB) ===")
        arms = []

        # 1) cache ramp: keep adding slots while VRAM headroom stays above target
        cache = q.get("cache_start", 1600)
        r = run_arm(tier, q, cache, 0.15, 0)
        arms.append(r)
        steps = 0
        while r["ok"] and r["free_at_load"] > VRAM_TARGET and cache < 4800 and steps < 3:
            cache += 600
            steps += 1
            r = run_arm(tier, q, cache, 0.15, 0)
            arms.append(r)
        good = [a for a in arms if a["ok"]]
        if not good:
            say(f"=== {tier}: every arm failed to load, skipping ===")
            continue
        if not r["ok"]:                       # overshot: back off to the last good size
            cache = good[-1]["cache"]
            r = good[-1]
        best = max(good, key=score)

        # 2) knob sweep at the winning cache size
        for pcie, q8 in ((0.05, 0), (0.30, 0), (best["pcie"], 1)):
            if (cache, pcie, q8) == (best["cache"], best["pcie"], best["q8"]):
                continue
            a = run_arm(tier, q, cache, pcie, q8)
            arms.append(a)
            if a["ok"] and score(a) > score(best):
                best = a
        say(f"=== BEST {tier}: chat {best['chat']} code {best['code']} "
            f"cache {best['cache']} pcie {best['pcie']} q8 {best['q8']} "
            f"free {best['free_at_load']} hit {best['hit']} ===")
        with open(BEST, "a") as f:
            f.write(json.dumps(best) + "\n")

if __name__ == "__main__":
    main()
