#!/usr/bin/env python3
"""Full CPU litany for the Qwen4-35B-A3B / MoE workload.

Emits machine-readable JSON + a markdown table so an i9-9820X run and a Z790 run can be diffed
directly. Every metric is one that actually moves this workload:

  * host memory: triad/copy/read bandwidth + dependent-load latency (768 MiB working set)
  * vector math: OpenBLAS sgemm/dgemm GFLOPS, single and all-core
  * integer SIMD: zstd level-3 compress, AES-256-GCM, SHA-256
  * the real thing: llama.cpp CPU-only prefill/decode on the actual 35B model, per thread count
  * sustain: 5 min all-core load, clock hold / temperature / throttle flags

Usage: python3 cpu_bench.py [--quick]
"""
import json, os, re, subprocess, sys, time, datetime, pathlib

HERE = pathlib.Path(__file__).resolve().parent
MODEL = os.path.expanduser("~/Downloads/qwen4-abl/UD-IQ4_XS/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf")
BENCH = os.path.expanduser("~/.local/opt/llama.cpp/b13046/llama-b13046/llama-bench")
NPROC = os.cpu_count() or 1
QUICK = "--quick" in sys.argv
out = {"when": datetime.datetime.now().isoformat(timespec="seconds"), "nproc": NPROC, "results": {}}

def run(cmd, timeout=1800, env=None):
    e = dict(os.environ); e.update(env or {})
    t0 = time.time()
    p = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, timeout=timeout, env=e)
    return p.stdout + p.stderr, time.time() - t0, p.returncode

def first(pattern, text, default=None, cast=float, group=1):
    m = re.search(pattern, text, re.M)
    return cast(m.group(group)) if m else default

# ---------------------------------------------------------------- inventory
lscpu, _, _ = run("lscpu")
dmidec, _, _ = run("sudo -n dmidecode -t memory 2>/dev/null")
out["cpu"] = {
    "model": first(r"Model name:\s*(.+)", lscpu, "?", str),
    "base_mhz": first(r"CPU max MHz:\s*([\d.]+)", lscpu),
    "threads": NPROC,
    "cores_per_socket": first(r"Core\(s\) per socket:\s*(\d+)", lscpu, 0, int),
    "l3_kb": first(r"L3 cache:\s*([\d.]+) (KiB|MiB)", lscpu),
    "flags_avx512": bool(re.search(r"\bavx512f\b", lscpu)),
    "flags_avx512_vnni": bool(re.search(r"\bavx512_vnni\b", lscpu)),
    "flags_avx_vnni": bool(re.search(r"\bavx_vnni\b", lscpu)),
    "governor": (run("cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")[0].strip()),
    "pstate_driver": (run("cat /sys/devices/system/cpu/intel_pstate/status")[0].strip()),
}
speeds = [int(x) for x in re.findall(r"Configured Memory Speed:\s*(\d+)", dmidec)]
sizes = re.findall(r"^\s*Size:\s*(\d+) (?:GB|GiB)", dmidec, re.M)
out["memory_modules"] = {"count": len(sizes), "configured_mts": max(speeds) if speeds else None,
                        "theoretical_gbs": round(8 * (max(speeds) if speeds else 0) / 1000 * len(sizes), 1)}

# ---------------------------------------------------------------- memory
mem = {}
for t in (1, 4, 10, NPROC):
    txt, _, rc = run([str(HERE / "memlat"), str(t), "768"], timeout=600)
    try:
        mem[str(t)] = json.loads(txt.strip().splitlines()[-1])
    except Exception:
        mem[str(t)] = {"error": txt[-200:]}
out["results"]["memory"] = mem

# ---------------------------------------------------------------- BLAS GFLOPS
blas = {}
sys.path.insert(0, os.path.dirname(sys.executable))
codes = {"single_1t": "import numpy as np,time;s=2048;n=3;a=np.random.rand(s,s).astype('float32');b=a.copy();t=time.time();\nfor _ in range(n):a@b\nprint(2*s**3*n/(time.time()-t)/1e9)",
         "single_all": None}
def gflops(threads, dtype="float32", size=2048, reps=3):
    code = f"""
import numpy as np, time
s={size}; n={reps}
a=np.random.rand(s,s).astype("{dtype}"); b=a.copy()
a@b
t=time.time()
for _ in range(n): a@b
print(2*s**3*n/(time.time()-t)/1e9)
"""
    txt, _, rc = run([sys.executable, "-c", code], timeout=600,
                     env={"OPENBLAS_NUM_THREADS": str(threads), "OMP_NUM_THREADS": str(threads),
                          "MKL_NUM_THREADS": str(threads)})
    return first(r"^([\d.]+)\s*$", txt, None, float, 1)
for name, th, dt in (("sgemm_1t", 1, "float32"), ("sgemm_all", NPROC, "float32"),
                     ("dgemm_1t", 1, "float64"), ("dgemm_all", NPROC, "float64")):
    blas[name] = gflops(th, dt)
out["results"]["blas_gflops"] = blas

# ---------------------------------------------------------------- integer SIMD
simd = {}
txt, _, _ = run("zstd -b3 -i1 -q /dev/null 2>/dev/null || true")
data = os.urandom(64 << 20)
open("/tmp/_zstd_in", "wb").write(data)
txt, dt, _ = run("zstd -3 -q -f /tmp/_zstd_in -o /tmp/_zstd_out 2>&1")
simd["zstd_l3_mbs"] = round(len(data) / dt / 1e6, 1)
def openssl_bulk(cipher):
    """Last (8192-byte) column of `openssl speed`, converted from k-bytes/s to MB/s."""
    txt, _, _ = run(f"openssl speed -evp {cipher} -seconds 3 2>&1")
    line = next((l for l in txt.splitlines() if l.strip().lower().startswith(cipher.lower())), "")
    nums = re.findall(r"([\d.]+)k", line)
    return round(float(nums[-1]) / 1000, 1) if nums else 0.0

simd["aes256gcm_mbs"] = openssl_bulk("aes-256-gcm")
simd["sha256_mbs"] = openssl_bulk("sha256")
out["results"]["integer_simd"] = simd

# ---------------------------------------------------------------- llama.cpp CPU-only (the real workload)
llama = {}
if os.path.exists(BENCH) and os.path.exists(MODEL):
    for t in ((1, 10) if QUICK else (1, 4, 10)):
        txt, dt, rc = run([BENCH, "-m", MODEL, "-ngl", "0", "-t", str(t), "-p", "128", "-n", "32",
                           "-r", "2", "-o", "json"], timeout=2400,
                          env={"LD_LIBRARY_PATH": os.path.expanduser("~/.local/opt/cuda-12.9.2/lib64")})
        try:
            rows = json.loads(txt[txt.index("["):txt.rindex("]") + 1])
            llama[str(t)] = {f"{r['n_prompt'] if r['n_prompt'] else r['n_gen']}_{'pp' if r['n_prompt'] else 'tg'}_tps": r["avg_ts"] for r in rows}
        except Exception:
            llama[str(t)] = {"error": txt[-300:]}
out["results"]["llama_cpp_cpu_only"] = llama

# ---------------------------------------------------------------- sustain
if not QUICK:
    run("stress-ng --cpu %d --cpu-method matrixprod --timeout 300s --metrics-brief > /tmp/stress.log 2>&1 &" % NPROC)
    samples = []
    for _ in range(30):
        txt, _, _ = run("nvidia-smi --query-gpu=clocks.sm --format=csv,noheader -i 1", timeout=20)
        clocks, _, _ = run("awk -F: '/cpu MHz/{s+=$2;n++} END{printf \"%.0f\", s/n}' /proc/cpuinfo")
        temps, _, _ = run("cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -1")
        samples.append({"cpu_mhz": float(clocks or 0), "temp_c": (float(temps) / 1000 if temps.strip() else None)})
        time.sleep(10)
    run("pkill stress-ng")
    mhz = [s["cpu_mhz"] for s in samples if s["cpu_mhz"]]
    tmax = max([s["temp_c"] for s in samples if s["temp_c"]] or [0])
    out["results"]["sustain"] = {"samples": len(samples), "cpu_mhz_min": min(mhz) if mhz else None,
                                 "cpu_mhz_avg": round(sum(mhz) / len(mhz)) if mhz else None,
                                 "cpu_mhz_max": max(mhz) if mhz else None, "temp_max_c": tmax}

# ---------------------------------------------------------------- write
stamp = datetime.datetime.now().strftime("%Y-%m-%d")
out["label"] = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "host"
jf = HERE / f"cpu-bench-{out['label']}-{stamp}.json"
jf.write_text(json.dumps(out, indent=2))

def row(k, v): return f"| {k} | {v} |\n"
md = [f"# CPU litany — {out['label']} ({out['when']})\n\n",
      f"**{out['cpu']['model']}**, {out['cpu']['threads']} threads, "
      f"{out['memory_modules']['count']} DIMMs @ {out['memory_modules']['configured_mts']} MT/s "
      f"({out['memory_modules']['theoretical_gbs']} GB/s theoretical), "
      f"AVX-512 {'yes' if out['cpu']['flags_avx512'] else '**no**'}, "
      f"AVX-512-VNNI {'yes' if out['cpu']['flags_avx512_vnni'] else 'no'}, "
      f"AVX-VNNI {'yes' if out['cpu']['flags_avx_vnni'] else 'no'}, "
      f"governor `{out['cpu']['governor']}`, pstate `{out['cpu']['pstate_driver']}`\n\n"]
md.append("## Host memory\n\n| threads | triad GB/s | copy GB/s | read GB/s | latency ns |\n|---:|---:|---:|---:|---:|\n")
for t, v in out["results"]["memory"].items():
    if "error" not in v:
        md.append(f"| {t} | {v['triad_gbs']} | {v['copy_gbs']} | {v['read_gbs']} | {v['latency_ns']} |\n")
md.append("\n## Vector math (OpenBLAS, 2048² matmul)\n\n| test | GFLOPS |\n|---|---:|\n")
for k, v in out["results"]["blas_gflops"].items():
    md.append(f"| {k} | {v if v is not None else 'n/a'} |\n")
md.append("\n## Integer SIMD\n\n| test | MB/s |\n|---|---:|\n")
for k, v in out["results"]["integer_simd"].items():
    md.append(f"| {k} | {v} |\n")
if out["results"].get("llama_cpp_cpu_only"):
    md.append("\n## llama.cpp, CPU only (`-ngl 0`) — the actual workload\n\n| threads | prefill tok/s | decode tok/s |\n|---:|---:|---:|\n")
    for t, v in out["results"]["llama_cpp_cpu_only"].items():
        pp = next((x for k, x in v.items() if k.endswith("pp_tps")), "n/a")
        tg = next((x for k, x in v.items() if k.endswith("tg_tps")), "n/a")
        md.append(f"| {t} | {pp if pp=='n/a' else round(pp,1)} | {tg if tg=='n/a' else round(tg,1)} |\n")
if out["results"].get("sustain"):
    s = out["results"]["sustain"]
    md.append(f"\n## Sustain (5 min all-core `stress-ng --cpu-method matrixprod`)\n\n"
              f"clock hold: **{s['cpu_mhz_min']}–{s['cpu_mhz_max']} MHz** (avg {s['cpu_mhz_avg']}), "
              f"peak temp {s['temp_max_c']} °C\n")
md.append(f"\n_Raw JSON: `{jf.name}`_\n")
mf = HERE / f"CPU-BENCH-{out['label']}.md"
mf.write_text("".join(md))
print(jf)
print(mf)
print("".join(md))
