# Qwen4-35B-A3B at 38.7 tok/s on an 8 GB GTX 1070 — and why the 1660 Super gist actually won

**Skip to the interesting part:** we reproduced the 1660 Super result on a *different* GPU and got
~25% less throughput. Then we downloaded the exact model the gist used, ran the exact same command,
and got the same ~25% deficit. Then we ran the same model with every expert on the CPU alone.
That number explains the whole gap — and it isn't the GPU.

This is a Pascal-era Pascal card (GP104, 2016) doing 35B-parameter MoE decode at 38 tok/s on code,
with a 2018 HEDT CPU feeding it out of DDR4-2400.

| | chat, 256 tok | code, 256 tok |
|---|---:|---:|
| **GTX 1070 8 GB, llama.cpp (this report)** | **33.6 tok/s** | **38.7 tok/s** |
| **GTX 1070 8 GB, Strata** | **50.9 tok/s** | **56.4 tok/s** |
| **GTX 1070 8 GB, Strata + UD-IQ1_S** (2026-12-09) | **67.3 tok/s** | **76.0 tok/s** |
| same, long-form 800-token reply | 32.5 tok/s | — |
| same config, stock memory clocks | 31.4 | 32.9 |
| the 1660 Super gist, same model, our box | 31.7 | 34.4 |
| the 1660 Super gist, their box | 41.1 | 41.6 |

5-run warm averages, temperature 0, 256 generated tokens, fresh server per configuration.
Run-to-run spread is ±2–3 tok/s; treat differences under 3 as noise.

**Update 2026-12-09 — the 1070 is expert-residency-bound, not kernel-bound.** A seven-tier sweep
(IQ1_S, IQ1_M, IQ2_XS, Q2_K_XL, IQ3_XXS, Q3_K_XL, Q4_K_M) puts **UD-IQ1_S at 67.3 chat / 76.0 code**,
+13%/+17% over the IQ2_XS number above: 6.89 GiB of experts means **93.5% of them fit in 8 GB of VRAM**
at a 3800-slot cache, so barely anything goes over PCIe or to the host. The 4-bit and Q3 tiers cannot
get past ~half-resident. Full table, cache ramp, knob tests (spec depth, `--pcie-frac`, `STRATA_Q8_SM60`)
and the CPU-clock A/B are in **[RESULTS-1070-QUANT-SWEEP-2026-12-09.md](RESULTS-1070-QUANT-SWEEP-2026-12-09.md)**.

**Live page (graphs):** https://blackttc55.github.io/qwen4-35b-on-a-gtx-1070/ — the
sweep, the cache ramp, the 8 GB VRAM wall, the knob deltas and the prefill curves as inline
SVG, generated from the raw arm logs by `make_page.py`.

**Card comparison:** [COMPARISON-1070-vs-P100-2026-12-09.md](COMPARISON-1070-vs-P100-2026-12-09.md) —
the same eight quant tiers on a 16 GB Tesla P100, each card tuned to its own ceiling: **1070 = 67.3/76.0
tok/s on IQ1_S (93.5% of 6.89 GiB of experts resident)**, **P100 = 91.3/102.9 on Q4_K_M (89% of 18.77 GiB
resident, 256K context)**. Double the VRAM is worth **+35% decode and +75% prefill**, and it changes which
quant you can run at all.
Note the engine requirement: `v0.2.29` / `strata 0.1.77` added the low-bit expert types (16/17/19/22/29)
— before that IQ1_S refused to load, which is why 2-bit looked dead on Pascal.

---

## Hardware

| | This box | Gist box |
|---|---|---|
| GPU | GTX 1070 8 GB (GP104, sm_61, PCIe 3.0 **x8**), drives the display | GTX 1660 Super 6 GB (TU116, PCIe 3.0 **x4**) |
| CPU | i9-9820X — 10C/20T Skylake-X, 3.3 GHz base | i5-11600KF — 6C/12T Cypress Cove, ~4.8 GHz |
| RAM | 64 GB, 4×16 GB DDR4-2400 quad-channel (~77 GB/s) | 48 GB, mixed kit at JEDEC DDR4-2133 dual-channel (~34 GB/s) |
| Runtime | llama.cpp **b13046** (2026-12-07, `1.1.1-dev`), CUDA 12.8 build | llama.cpp with the MoE cache |

## The recipe

All routed experts stay in host RAM. A small adaptive hot-expert cache lives in VRAM. Almost all
cache misses are computed on the CPU instead of being uploaded over PCIe.

```sh
llama-server \
  -m Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf \
  -md MTP/mtp-Qwen4-35B-A3B-Q8_0.gguf --spec-type draft-mtp -ngld 99 --spec-draft-n-max 1 \
  -ngl 99 -cmoe --moe-cache-mib 2000 --moe-cache-cpu-share 0.99 \
  -ot per_layer_token_embd=CPU -fa on -c 2048 -ub 256 -b 256 \
  -t 10 -tb 10 --load-mode mmap -np 1
```

VRAM in use: **6.4 GB of 8 GB**, display included. Peak temperature 56 °C, ~100 W. Zero Xid errors.

The load is: 40 MoE layers × 256 experts, top-8 routing, on a 2016 Pascal card whose FP16 rate is
1/64 of its FP32 rate — irrelevant here, because the quantized matmul path is integer `dp4a`, not FP16.

## Tuning sweep

Warm average of 5 runs × 256 tokens, stock memory clocks, our IQ4_XS model.

| MoE cache | CPU share | threads | chat | code |
|---:|---:|---:|---:|---:|
| 2000 MiB | 0.99 | 10 | **31.4** | **32.9** |
| 2200 MiB | 0.99 | 10 | 29.4 | 31.9 |
| 2400 MiB | 0.99 | 14 | 29.4 | 32.3 |
| 2800 MiB | 0.99 | 10 | 30.5 | 32.4 |
| 2000 MiB | **0.95** | 10 | 29.0 | 31.8 |
| 2000 MiB | 0.99 | **16** | 28.4 | 32.6 |

Cache size across 2000–2800 MiB is a wash inside the noise floor. The two real signals: cutting the
CPU share to 0.95 is a loss (PCIe x8 uploads), and oversubscribing the CPU with 16 threads is a loss.
On the gist's model, 20 threads collapsed to 22.4/25.6 — hyperthreads are actively harmful here.

## Memory overclock

Pascal has **no** `nvidia-smi -lmc` support ("Setting locked Memory clocks is not supported for
GPU"). It does accept NV-CONTROL offsets, and on this driver those can be applied through the
**Wayland** display — no Xorg server, no session restart, no coolbits file:

```sh
sudo nvidia-settings -a "[gpu:0]/GPUMemoryTransferRateOffsetAllPerformanceLevels=500"
```

| mem offset | reported clock | chat | code | Xid |
|---:|---:|---:|---:|---:|
| +0 | 3802 MHz | 31.4 | 32.9 | 0 |
| **+500** | **4050 MHz** | **33.6** | **38.7** | **0** |
| +900 | 4252 MHz | 32.0 | 33.5 | 0 |
| +1200 | 4404 MHz | 30.5 | 39.5 | 0 |
| +1500 | 4551 MHz | 32.2 | 34.5 | 0 |

**Honest correction: the overclock contributes almost nothing, and the table above overstates it.**
Those rows came from separate server sessions, and the ±2–3 tok/s spread plus a slow thermal/warm-cache
drift is the same size as the supposed gain. A matched A/B with the offsets alternated on a warm server
gave **+0: 29.45 / 32.34** vs **+900: 29.88 / 32.65** — about **+1.5% / +1.0%**, which is noise.

The same test under Strata on the same card: **43.8 / 50.4 at +500** versus **43.6 / 50.3 stock**. Zero.

That is structural, not a failed overclock. On 8 GB the card holds only ~1.2 GiB of experts; the rest
stream from host RAM, so VRAM bandwidth is never the limiter. Nothing errored, nothing corrupted, and
the offset stayed applied for every published number — it just doesn't buy throughput. Anyone quoting
a memory-OC win on this workload should show an interleaved A/B, not two separate sessions.

### Host memory: it fits in 32 GB easily (cgroup-verified)

| MemoryMax | peak RSS | chat / code |
|---|---:|---|
| 32 GB | 18.0 GiB | 50.9 / 56.4 |
| 20 GB | 16.4 GiB | runs fine |
| 18 GB | 18.0 GiB | 35.5 / 40.2 (−30%) |

~18 GiB is the working set, 16.25 GiB of which is locked expert weights. At 32 GB there is ~14 GiB of
page-cache headroom; below ~20 GB the trunk/PLE mmap gets squeezed and throughput falls off a cliff.

## The part that matters: we ran their model on our box

Different model is a bad comparison, so we removed that variable. The gist used
`Chungulus/Qwen4-35B-A3B-Uncensored-MTP-GGUF` (`-Target-Q4_K_M.gguf`, 35.5 GB, plus its native Q8_0
MTP head). We downloaded it and ran their exact command.

| configuration (their model, their flags) | chat | code |
|---|---:|---:|
| 6 threads — their CPU's thread count | 31.7 | 34.3 |
| 10 threads — our CPU's core count | 31.6 | 34.4 |
| expert cache 3000 MiB instead of 2000 | 31.7 | 35.5 |
| CPU share 0.70 | 24.8 | 26.7 |
| 20 threads | 22.4 | 25.6 |
| **pure CPU** (`-ngl 0 --moe-cache-mib 0`) | **13.7** | **14.2** |
| their published result, on their hardware | 41.1 | 41.6 |

Same model, same flags, same prompts: 31.7/34.4 here versus 41.1/41.6 there. A real, repeatable ~25%
gap that is not the model, not the flags, not the thread count, not the cache size.

### The attribution

The pure-CPU run is the load-bearing measurement: with **every** expert computed on the CPU we get
13.7 tok/s. Adding the 1070 lifts that to 31.6 — a fixed **2.3× GPU multiplier**.

Now swap in their CPU. The i5-11600KF (Cypress Cove, ~4.8 GHz) is roughly **1.4×** the i9-9820X
(Skylake-X, 3.3 GHz base) per core on this integer matmul, which puts *their* pure-CPU rate near
19–20 tok/s. Apply the same 2.3× GPU multiplier:

> 2.3 × 19 ≈ **44 tok/s** — which is exactly where their 41–42 lands.

So the 1660 Super was never doing anything the 1070 can't. It is a fixed multiplier on top of a CPU
that is 40% faster per core. And note the hardware inversion: we have **2.3× their host memory
bandwidth** (77 GB/s vs 34 GB/s) and still lose. If this workload were memory-bandwidth-bound we would
be far ahead. It isn't. It is bound by CPU integer throughput on the experts that miss the cache.

The practical conclusion: on a setup like this, **the CPU is the model's engine and the GPU is a
2–2.5× accessory**. A cheap modern 6-core (5600X / 12600K) would put this 1070 at ~40 tok/s. No
llama.cpp flag will.

## What we ruled out

- **More VRAM.** The card has 8 GB vs their 6, and a 50% larger expert cache bought ~1 tok/s on code
  only. Cache hit rate is not the binding constraint.
- **More threads.** 6 ≈ 10 threads; 20 is much worse.
- **More GPU work.** Lowering the CPU share to 0.70 (uploading more misses) collapses to 24.8/26.7 —
  the same trap the gist documented at 0.5.
- **`--n-cpu-moe N` layering.** Worse than `-cmoe` at every N tried; it spends VRAM on expert layers
  that the hot-expert cache uses better.
- **The quant family as the explanation.** They run Q4_K_M, we run IQ4_XS. Once we ran *their* exact
  Q4_K_M file we got the same ~32/34, so the quant was never the gap — though IQ4_XS plus a separate
  11.5 GB PLE shard is measurably more host-side work per token.
- **The MTP head.** Draft acceptance was 83% chat / 89–93% code here versus their 70–82% / 89–94%.
  Speculation is not our deficit.

## Reproduce

```sh
# 1. Model — abliterated IQ4_XS (2 gguf shards) + upstream MTP head
hf download SC117/Qwen4-35B-A3B-abliterated-UD-GGUF --include "UD-IQ4_XS/*" --local-dir .
hf download unsloth/Qwen4-35B-A3B-GGUF --include "MTP/mtp-Qwen4-35B-A3B-Q8_0.gguf" --local-dir .

# 2. llama.cpp nightly with Qwen4 + MoE cache support (b13046 was the tip at the time)
#    https://github.com/ggml-org/llama.cpp/releases/tag/b13046

# 3. Run it (scripts/run_qwen4_1070.sh)
CUDA_VISIBLE_DEVICES=2 ./run_qwen4_1070.sh

# 4. Memory OC (Pascal: no nvidia-smi -lmc; NV-CONTROL offset over Wayland works)
sudo nvidia-settings -a "[gpu:0]/GPUMemoryTransferRateOffsetAllPerformanceLevels=500"

# 5. Benchmark
python3 bench5.py    # 5 runs, warm average, draft acceptance
python3 outcheck.py  # greedy-output hash — catches silent OC corruption
```

## Honest notes

- **Sample size.** Two prompts, 5 runs, 256 tokens, one machine. The ±2–3 tok/s spread is bigger than
  most of the differences in the tuning table. The 2.3× multiplier and the 1.4× CPU ratio are the
  durable numbers; individual table cells are not.
- **Numbers decay.** After ~4 consecutive reps our chat rate drifts down (38.5 → 32.9) while the gist's
  flat-lined. We did not fully explain that; the shared display and page-cache pressure on a 35 GB
  mmap are the suspects. It is why we report 5-run warm averages rather than best-of.
- **First request is always slow.** The expert cache starts cold; run 1 is 3–7 tok/s under steady state.
- **Prefill is weak** (~58 tok/s) because experts are paged from RAM. This is a decode-focused setup;
  it is not what you want for long-prompt RAG.
- **Outputs are not bit-identical** across cache sizes or OC levels: which experts run on the GPU
  changes floating-point accumulation order. Coherent throughout, just not reproducible byte-for-byte.
- **The OC does not persist** across a driver reload or reboot; re-apply it from a boot hook.
- **Our model adds a separate 11.5 GB PLE table** that the gist's single 33.5 GB file does not carry as
  a distinct shard. That is real extra host traffic, and it is a plausible reason our tuned IQ4_XS
  lands at ~34/39 rather than higher.

## Why bother with a 1070 in 2026

Because the constraint is instructive. A 35B MoE with 3B active parameters is tantalising on old
hardware, and the intuition everyone reaches for — bigger cache, more GPU — is wrong twice. The
working configuration moves work *off* the GPU and *onto* the CPU, then buys back only the experts
that actually fire. The card is not running the model. It is accelerating the part of the model that
a 2016 GPU happens to be good at, while a 2018 CPU does the rest out of surplus quad-channel RAM.

Take the gist's methodology seriously and your hardware honestly, and the numbers are boringly
predictable: 2.3× GPU multiplier × CPU speed. No heroics required — which is the actual point.

---

*Benchmarks: 2026-12-07, llama.cpp b13046, CUDA 12.8, driver 580.196.07. Scripts and raw sweep logs
included alongside this file. Methodology adapted from
[Cavemanmining's 1660 Super hot-expert-cache report](https://gist.github.com/Cavemanmining/ec39cc29b95909b529c5740d15d53b1e),
which is the reason any of this works.*

---

## Pre-registered predictions: RTX 5060 8 GB on Core Ultra 4 (Nova Lake)

*Written 2026-12-07, before the hardware exists. Scored when it does — including the misses.*

### Scorecard: what this page already got wrong

| claim, as published | verdict |
|---|---|
| "+500 memory offset is the sweet spot, 33.6/38.7 vs 31.4/32.9" | **wrong** — interleaved A/B gives +1.5%/+1.0%, i.e. noise |
| "Strata on the 1070 runs at 44.2 / 50.3" | **wrong** — the P100 engine was competing for RAM and CPU; clean box is 50.9 / 56.4 |
| "It's the CPU, not the card" (GPU = 2.3× multiplier) | held — pure CPU 13.7 → 31.6 tok/s with the card |
| "Cache size dominates on Pascal" | held — 7 GB → 40.4, 9 GB → 45.9, 11 GB → 48.4 on one card |
| "PCIe ×16 wouldn't help at `share 0.99`" | untested; reasoning only (~0.3% link utilization) |

Two of five wrong, both in the same direction: *comparing two sessions and calling it an effect.*
That is the failure mode to watch on the next box too.

### Predictions to check

1. **Strata on a 5060: 100–130 tok/s** chat/code. Floor if things go badly: 70–90.
2. **llama.cpp on the same box: 55–75** — Strata's kernel advantage should persist, but the gap narrows
   as the link stops being the constraint.
3. **The optimum config moves.** `--moe-cache-cpu-share` 0.99 → **0.5–0.7**; `--pcie-frac` 0.05 → **0.2–0.4**.
   At 31.5 GB/s (Gen5 ×8) uploads stop being poison and the GPU should take over the majority of misses.
4. **Resident experts rise from 779 to ~2,500–4,000** — still under 5% of the 10,240, because 8 GB is 8 GB.
5. **Pure CPU on a Nova Lake part at DDR5-8000: 25–30 tok/s** (measured here: 13.7).
6. **A GDDR7 memory overclock buys ≤2%**, i.e. noise again, for the same structural reason: nothing in
   this workload saturates VRAM bandwidth when the working set doesn't fit.
7. **It loses to the P100 pair at long context.** At 32K+ tokens the 8 GB card should fall below
   85.3 / 98.0 — KV plus weights stop fitting and streaming has no cache to amortise into.

### What would falsify the model

- If sm_120 builds fine **and** the 5060 still lands under 70 tok/s, then residency dominates the link,
  and my "4× PCIe ≈ 2× throughput" reasoning is wrong.
- If `--moe-cache-cpu-share 0.99` is *still* optimal at 31.5 GB/s, then upload cost was never the
  constraint and the whole PCIe story for 8 GB cards is a red herring.

### Scoring protocol

Same two prompts, 256 generated tokens, temp 0, thinking off, fresh server per configuration,
5-run warm average — `bench5.py` / `bench_strata.py` in this repo. **Machine idle of other engines**;
that mistake alone cost 6 tok/s on the last round.
