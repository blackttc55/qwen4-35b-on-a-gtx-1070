# GTX 1070 quant sweep — IQ1_S wins, 67.3 / 76.0 tok/s (2026-12-09)

Same box, same engine, same harness as the rest of this repo. The previous best on this card was
**IQ2_XS at 59.5 / 64.9 tok/s** (2026-12-08). Seven tiers later the winner is **UD-IQ1_S at 67.3 /
76.0** — **+13% chat / +17% code** — and the reason is boring and repeatable: on an 8 GB card the
binding term is **how many experts are resident in VRAM**, not how many bytes the file has.

| tier | experts (GiB) | best cache | VRAM free | expert hit | chat tok/s | code tok/s |
|---|---:|---:|---:|---:|---:|---:|
| **UD-IQ1_S** | **6.89** | 3800 | 339 MiB | **93.5%** | **67.3** | **76.0** |
| UD-IQ1_M | 7.89 | 3400 | 435 MiB | 89.9% | 66.1 | 75.0 |
| UD-IQ2_XS (abl) | 9.48 | 2400 | 431 MiB | 81.7% | 60.5 | 66.2 |
| GSQ-RCO IQ2_S | 9.39 | — | — | — | not run (see below) | |
| GSQ-RCO Q2_K_XL | 10.32 | — | — | — | not run (see below) | |
| UD-Q2_K_XL (abl) | 12.36 | 1800 | 507 MiB | 75.0% | 55.1 | 62.2 |
| UD-IQ3_XXS | 13.20 | 1600 | 333 MiB | 72.3% | 51.7 | 56.6 |
| UD-Q3_K_XL (abl) | 15.03 | 1600 | 333 MiB | 64.9% | 50.1 | 56.6 |
| UD-Q4_K_M (abl, ref) | 18.77 | ~600 | ~350 MiB | ~35% | 48.6 | 53.8 |
| UD-IQ4_XS (12-08 ref) | 16.25 | 855 | — | ~50% | 53.4 | 60.9 |

256-token generations, `temperature 0`, thinking off, 5-run warm mean (8 runs here), engine-side
`timings.predicted_per_second`. GPU: GTX 1070 8 GB, sm_61, driver 580.196.07, display GPU.
CPU: i9-9820X, 4.6 GHz all-core / `performance`, 4×16 GB DDR4-2400. P100 engine stopped for every arm.

## The two findings

**1. Smaller experts beat better kernels on 8 GB.** IQ1_S carries 6.89 GiB of routed experts, so
**93.5% of expert lookups hit VRAM** at a 3800-slot cache and only ~6.5% are fetched over PCIe or
computed on the host. IQ2_XS has to stop at 2400 slots (81.7% hit) and the 4-bit tiers run out of
VRAM before half their experts are resident. On the Tesla P100 the ranking is the *opposite*
(Q4_K_M > IQ4_XS > IQ2_XS, see `RESULTS.md`) because there 18.8 GiB of experts still leaves 37% of a
16 GiB card resident and the dequant kernel dominates. Both results are the same physics pointing
opposite ways: what matters is `resident_bytes / expert_bytes`, and the card that can hold most of
its experts wins regardless of quant format.

**2. The cache ramp is monotone and that is the whole tune.** IQ1_S, everything else fixed:

| expert cache | VRAM free | hit | chat | code |
|---:|---:|---:|---:|---:|
| 1600 | 1993 MiB | 75.8% | 61.3 | 71.4 |
| 2200 | 1511 MiB | 82.3% | 64.9 | 73.9 |
| 2800 | 1027 MiB | 87.9% | 66.0 | 74.9 |
| 3400 | 545 MiB | 91.8% | 66.5 | 75.5 |
| **3800** | **339 MiB** | **93.5%** | **67.3** | **76.0** |
| 4200 | 339 MiB | 93.5% | 67.2 | 75.9 |

4200 is identical to 3800 — the engine clamps the cache to what fits, so 3800 is already the ceiling.
339 MiB free is the safe floor measured on this card (330 MiB ran 10/10 clean on 12-08; below ~512 MiB
Strata's own log warns the driver starts demoting VRAM). **If you publish your own numbers from a
different 1070, use 3400 (-1.5%) — a bigger desktop or a second monitor can eat that 200 MiB.**

## Knobs that do not pay (IQ1_S, cache 3400/3800)

| arm | chat | code | note |
|---|---:|---:|---|
| `--pcie-frac 0.05` | 65.5 | 77.4 | best code; the default 0.15 is 66.5/75.5 |
| `--pcie-frac 0.30` | 64.6 | 74.9 | worse at 92.9% hit — nothing left to spill |
| `STRATA_Q8_SM60=1` | 64.9 | 76.6 | -2% chat; the Q8 dense packing costs VRAM it needs |
| `--spec 2` | 62.0 | 65.2 | acceptance jumps 63.8% → 77.4%, throughput falls: verification is the cost |
| `--spec 4` | 60.2 | 73.8 | acceptance collapses to 52.1% |
| `--max-context 4096` | 65.5 | 77.3 | no change: at 8K context KV is not what limits the cache |

`STRATA_Q8_SM60=1` is **not** just a small loss on the bigger tiers: on Q3_K_XL it drops the card from
50.1/56.6 to **38.9/39.6** with draft acceptance collapsing 70.4% → 33.8%. Keep it off on GP104.

## Quality smoke test (not a benchmark)

Three prompts at the winning config, thinking off:

- multi-step arithmetic (480 crates, 3/8 shipped, +150, -40%): **270** — correct, steps shown.
- `longest_palindromic_substring` with docstring + example: expand-around-centre, correct, runnable.
- "three most regular-season wins in 2015-16 and their totals": answered Warriors 73-9 and then said it
  was not confident on the other two totals instead of inventing them.

That is an IQ1 quant behaving itself on a 35B-A3B MoE — the routed experts are 2-bit-ish, the dense
trunk is untouched, and the model is still coherent on structured tasks. It is not a substitute for
a real eval; see the caveat at the bottom.

## How to reproduce

```bash
# 1. download shard 1 only. Every 11.52 GB shard 2 in this family is the SAME LFS blob
#    (sha256 419b93856e79...), so tiers share it:
huggingface-cli download unsloth/Qwen4-35B-A3B-GGUF \
  UD-IQ1_S/Qwen4-35B-A3B-UD-IQ1_S-00001-of-00002.gguf --local-dir ~/Downloads/qwen4-sweep
ln ~/Downloads/qwen4-abl/UD-IQ4_XS/*-00002-of-00002.gguf \
   ~/Downloads/qwen4-sweep/UD-IQ1_S/Qwen4-35B-A3B-UD-IQ1_S-00002-of-00002.gguf

# 2. trunk view (drops the in-file MTP block, splits the fused GDN tensors)
python tools/qwen4_split_gguf.py \
  --gguf UD-IQ1_S/Qwen4-35B-A3B-UD-IQ1_S-00001-of-00002.gguf --out UD-IQ1_S/trunk40.gguf
#   engine without IQ1_S expert kernels? add --iq1s-as-iq1m (bit-exact rewrite to IQ1_M)

# 3. pack (needs `compat-bf16` for ordinary Unsloth files)
python tools/iq_pack.py --gguf UD-IQ1_S/trunk40.gguf --out ~/.local/share/strata-qwen/pack-qwen4-iq1s \
  --experts-bin --compat-bf16

# 4. serve + bench (config in configs/, harness in bench_strata.py)
python -m serve.server --engine strata --config strata-qwen-1070-iq1s-fast.json \
  --host 127.0.0.1 --port 8091 --offline --no-api-key
python bench_strata_n.py iq1s 8
```

Engine build: `strata 0.1.77` from `v0.2.29`, `-DSTRATA_GEOMETRY=q4_lite -DSTRATA_EXPERIMENTAL_SM60=ON
-DCMAKE_CUDA_ARCHITECTURES=61`. **v0.2.29 is required** — it added the low-bit expert types to the CUDA
`STRATA_D_FMTS` table (16/17/19/22/29). Before that, an IQ1_S file refused to load at all ("no GPU
kernels for this type"), which is why the 12-06 sweep concluded 2-bit was dead on this card. It was not
dead, it was unbuildable.

## CPU clock, measured the same day

Because everyone will ask: the CPU is at **4.6 GHz all-core / `performance`**, and it is worth
**+1.6% chat / +2.4% code** over 4.4 GHz (4 interleaved pairs, 8 reps/arm, cap verified at 4396/4591
MHz under load, 4/4 pairs positive both prompts). The +45% that showed up earlier when this box went
from "4.4" to "4.6" was **the governor** — the older baseline had been taken under `schedutil`, which
was parking cores at 3.7-4.4 GHz. On an 8 GB card with 93% expert residency there is very little host
compute left to speed up.

## Caveats

- IQ1 tiers are the **base** model (unsloth): SC117 ships only IQ2_XS / IQ4_XS / K-quants for the
  abliterated build, so IQ1_S/IQ1_M rows are not the same weights as the (abl) rows. Format effect is
  much larger than that difference here, but do not read the abliterated-vs-base gap off this table.
- 8 reps per arm, ±2-3 tok/s run-to-run noise; deltas under ~4% on this page need the paired arms to
  mean anything. The cache ramp is a 10-point effect and is safe.
- One card, one box, one driver. Nothing here is a quality claim — probe before you trust an IQ1 quant
  with real work.

## Addendum 2026-12-09 — the memory overclock pays now (+2.3% code)

The 12-07 conclusion "the +500 memory offset is noise" was measured when only ~50% of experts were
resident (IQ4_XS, and llama.cpp before it). IQ1_S changes the regime, so it was retested the same way as
every other claim here: one warm engine, only the offset moving, order interleaved
(stock, +500, +500, stock), 8 reps per prompt, memory clock sampled continuously.

| arm | mem clock | chat | code |
|---|---:|---:|---:|
| stock (a) | 3802 MHz | 66.90 | 76.70 |
| **+500 (a)** | **4050 MHz** | 67.40 | **78.60** |
| **+500 (b)** | **4050 MHz** | 66.20 | **78.70** |
| stock (b) | 3802 MHz | 66.20 | 77.10 |
| **mean delta** | +248 MHz | **+0.4%** | **+2.3%** |

Paired code deltas +1.90 / +1.60 tok/s; chat deltas +0.50 / 0.00 — code is ~3x arm-to-arm noise
(sd 0.20 stock, 0.05 with the offset) and chat is inside it. Peak 67 C, 60-68 W of 150 W, zero Xid.

**Why the flip.** Decode here is not bandwidth-bound in general — that is why 2-bit did not help and why
Q4_K_M beats IQ2_XS on the P100. But at 93.5% residency the expert stream is read out of VRAM instead of
PCIe/host RAM, so VRAM bandwidth enters the window. The code prompt (acceptance 82-84%, longer token runs
per verification window) is the shape that shows it; chat (61-65%) does not.

Practically: `sudo nvidia-settings -a "[gpu:0]/GPUMemoryTransferRateOffsetAllPerformanceLevels=500"`
**after every driver load** (it does not persist), reset with `=0`. It buys no VRAM — this card is still
339 MiB from the wall at 3,800 slots — so do not spend the offset as if it were headroom.
