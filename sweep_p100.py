#!/usr/bin/env python3
"""Same sweep as the 1070, on the Tesla P100 (16 GB, sm_60).

Each card is run at ITS OWN maximum, not a matched handicap: the P100 gets the
canonical big-context config (256K context, --kv-resident 32768, --prefill 16384)
and as much expert cache as 16 GB will hold, because that is the whole point of
the extra VRAM. The harness is identical to the 1070 sweep (256-token gens, T=0,
thinking off, warm mean) so decode numbers are comparable; the P100 additionally
gets a prefill probe at large contexts, which an 8 GB card cannot reach at all.

GP100 knobs: STRATA_Q8_SM60=1 is the default and worth ~15%; spec 3 is the
sweet spot; cache size dominates.

usage: sweep_p100.py <tier> [...]
"""
import json, os, re, signal, subprocess, sys, time, urllib.request

BASE = os.path.expanduser("~/.local/share/strata-qwen")
PY = f"{BASE}/venv/bin/python"
TERM = os.path.expanduser("~/Projects/Strata-0.2.29/terminal")
BENCH = os.path.expanduser("~/Projects/llama1070/bench_p100_n.py")
TEMPLATE = f"{BASE}/strata-qwen-p100-q4km-fast.json"
LOG = "/var/tmp/logs-p100/sweep.log"
RES = "/var/tmp/logs-p100/sweep-results.jsonl"
BEST = "/var/tmp/logs-p100/sweep-best.jsonl"
PORT = 8092
REPS = 6
GPU_UUID = "GPU-7c253a4d-53c5-d604-86fb-b3d147c904f3"
VRAM_TARGET = 700         # stop ramping when free VRAM drops to this
GIDX = 1                  # nvidia-smi index of the P100 on this box

def say(*a):
    os.makedirs("/var/tmp/logs-p100", exist_ok=True)
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {' '.join(str(x) for x in a)}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")

def gpu():
    out = subprocess.run(
        ["nvidia-smi", "--query-gpu=index,memory.used,memory.free,temperature.gpu,clocks.sm,power.draw",
         "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout.strip().splitlines()
    for line in out:
        parts = [x.strip() for x in line.split(",")]
        if int(parts[0]) == GIDX:
            return dict(used=int(parts[1]), free=int(parts[2]), temp=int(parts[3]),
                        sm=int(parts[4]), pw=parts[5])
    return dict(used=0, free=0, temp=0, sm=0, pw="?")

def health():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2) as r:
            return json.load(r)
    except Exception:
        return None

def start_engine(cfg_path):
    subprocess.run(["fuser", "-k", f"{PORT}/tcp"], capture_output=True)
    time.sleep(1)
    logf = open("/var/tmp/logs-p100/sweep-serve.log", "ab")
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
    env = dict(os.environ, STRATA_PORT=str(PORT))
    out = subprocess.run([PY, BENCH, label, str(reps)], capture_output=True, text=True, env=env).stdout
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
    try:
        txt = open("/var/tmp/logs-p100/sweep-serve.log", errors="ignore").read()[-40000:]
        hits = re.findall(r"expert cache ([\d.]+)% hit", txt)
        return float(hits[-1]) if hits else None
    except Exception:
        return None

def make_cfg(tier, q, cache, pcie, q8, spec=3, ctx=262144):
    cfg = json.load(open(TEMPLATE))
    cfg["model_name"] = q["model_name"] + " (Tesla P100, 1328/250W)"
    cfg["model"] = q["trunk"]
    cfg["tokenizer"] = f"{BASE}/{q['pack']}/tokenizer"
    cfg["log"] = f"{BASE}/engine-p100-{tier}.log"
    cfg["port"] = PORT
    cfg["env"]["STRATA_Q8_SM60"] = "1" if q8 else "0"
    cfg["env"]["CUDA_VISIBLE_DEVICES"] = GPU_UUID
    cfg.pop("aliases", None)
    a = cfg["args"]
    def setarg(flag, val):
        if flag in a:
            a[a.index(flag) + 1] = str(val)
        else:
            a.extend([flag, str(val)])
    for flag, val in (("--pack", f"{BASE}/{q['pack']}"), ("--native", q["trunk"]),
                      ("--native-dense-gguf", q["trunk"]), ("--ple-gguf", q["ple"]),
                      ("--expert-cache", cache), ("--pcie-frac", pcie), ("--spec", spec),
                      ("--max-context", ctx), ("--kv-resident", 32768), ("--prefill", 16384),
                      ("--vram-reserve-mib", 640)):
        setarg(flag, val)
    path = f"{BASE}/strata-qwen-p100-{tier}-sweep.json"
    json.dump(cfg, open(path, "w"), indent=1)
    return path

def run_arm(tier, q, cache, pcie, q8, spec=3, ctx=262144):
    label = f"p100-{tier}-c{cache}-p{pcie}-q{q8}-s{spec}"
    cfg = make_cfg(tier, q, cache, pcie, q8, spec, ctx)
    say(f"--- arm {label}")
    p = start_engine(cfg)
    if p is None:
        say(f"    LOAD FAILED {label}")
        return dict(tier=tier, label=label, cache=cache, pcie=pcie, q8=q8, spec=spec, ctx=ctx, ok=False)
    g = gpu()
    chat, code, acc = bench(label)
    hit = cache_hit()
    g2 = gpu()
    stop_engine(p)
    rec = dict(card="P100", tier=tier, label=label, cache=cache, pcie=pcie, q8=q8, spec=spec, ctx=ctx,
               ok=chat is not None, free_at_load=g["free"], chat=chat, code=code, acc=acc, hit=hit,
               temp_peak=g2["temp"], sm=g2["sm"], pw=g2["pw"])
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
        say(f"=== P100 sweep {tier} start (free {gpu()['free']} MiB) ===")
        arms = []
        cache = q.get("cache_start", 4000)
        r = run_arm(tier, q, cache, 0.05, 1)
        arms.append(r)
        steps = 0
        while r["ok"] and r["free_at_load"] > VRAM_TARGET and steps < 5:
            cache += 3000
            steps += 1
            r = run_arm(tier, q, cache, 0.05, 1)
            arms.append(r)
        good = [a for a in arms if a["ok"]]
        if not good:
            say(f"=== {tier}: nothing loaded ===")
            continue
        if not r["ok"]:
            r = good[-1]
            cache = r["cache"]
        best = max(good, key=score)
        knob_cache = best["cache"]
        knobs = [(knob_cache, 0.15, 1, 3), (knob_cache, best["pcie"], 0, 3),
                 (knob_cache, best["pcie"], 1, 4)]
        for cache_k, pcie, q8, spec in knobs:
            if (cache_k, pcie, q8, spec) == (best["cache"], best["pcie"], best["q8"], best["spec"]):
                continue
            a = run_arm(tier, q, cache_k, pcie, q8, spec)
            arms.append(a)
            if a["ok"] and score(a) > score(best):
                best = a
        say(f"=== P100 BEST {tier}: chat {best['chat']} code {best['code']} "
            f"cache {best['cache']} pcie {best['pcie']} q8 {best['q8']} free {best['free_at_load']} "
            f"hit {best['hit']} ===")
        with open(BEST, "a") as f:
            f.write(json.dumps(best) + "\n")

if __name__ == "__main__":
    main()
