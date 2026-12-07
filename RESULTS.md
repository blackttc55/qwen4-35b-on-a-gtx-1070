# Qwen4-35B-A3B on a single GTX 1070 (8 GB) — llama.cpp

**Status: running.** `http://127.0.0.1:8090/v1` (OpenAI-compatible), model
`Qwen4-35B-A3B-abliterated-UD-IQ4_XS` (IQ4_XS, 32 GB on disk) + the 2026-12-07 MTP draft head.
Recipe adapted from the 1660 Super hot-expert-cache gist
(<https://gist.github.com/Cavemanmining/ec39cc29b95909b529c5740d15d53b1e>).

## Hardware

| | |
|---|---|
| GPU | GTX 1070 8 GB (GP104, sm_61, PCIe 3.0 x8), also drives the display |
| CPU | i9-9820X, 10C/20T, 3.3 GHz |
| RAM | 64 GB (4 × 16 GB DDR4-2400, quad-channel, ~77 GB/s theoretical) |
| Runtime | llama.cpp **b13046** (2026-12-07, `1.1.1-dev`, commit 90cbf22e9), CUDA 12.8 build |
| Model | `Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf` + PLE shard 2 |
| Draft | `MTP/mtp-Qwen4-35B-A3B-Q8_0.gguf` (2026-12-07 weights), `--spec-type draft-mtp` |

## Command

`run_qwen4_1070.sh`:

```
llama-server -m <shard1> -md <mtp sidecar> --spec-type draft-mtp -ngld 99 --spec-draft-n-max 1 \
  -ngl 99 -cmoe --moe-cache-mib 2000 --moe-cache-cpu-share 0.99 \
  -ot per_layer_token_embd=CPU -fa on -c 2048 -ub 256 -b 256 \
  -t 10 -tb 10 --load-mode mmap -np 1 --host 127.0.0.1 --port 8090
```

All MoE experts live in host RAM (`-cmoe`); a 2000 MiB adaptive cache holds hot experts on the card;
99% of cache misses are computed on the CPU. VRAM used: 6.5 GB of 8 GB (display included).

## Tuning sweep (5 runs × 256 tokens, warm average, stock clocks)

| MoE cache | share | threads | chat tok/s | code tok/s |
|---:|---:|---:|---:|---:|
| 2000 | 0.99 | 10 | **31.4** | **32.9** |
| 2200 | 0.99 | 10 | 29.4 | 31.9 |
| 2400 | 0.99 | 14 | 29.4 | 32.3 |
| 2800 | 0.99 | 10 | 30.5 | 32.4 |
| 2000 | 0.95 | 10 | 29.0 | 31.8 |
| 2000 | 0.99 | 16 | 28.4 | 32.6 |

Run-to-run spread is ±2–3 tok/s, so cache sizes in the 2000–2800 range are a wash. The real signals:
`share 0.95` and `-t 16` are both worse (PCIe uploads / CPU oversubscription). 2000 / 0.99 / 10 kept.

## Memory overclock

Pascal has **no** `nvidia-smi -lmc` support ("Setting locked Memory clocks is not supported for GPU").
It does accept NV-CONTROL offsets, and on this driver those can be applied through the **Wayland**
display — no Xorg server, no session restart, no coolbits file:

```sh
sudo nvidia-settings -a "[gpu:0]/GPUMemoryTransferRateOffsetAllPerformanceLevels=500"
```

| mem offset | reported clock | chat | code | Xid |
|---:|---:|---:|---:|---:|
| +0 | 3802 MHz | 31.4 | 32.9 | 0 |
| +500 | 4050 MHz | 33.6 | 38.7 | 0 |
| +900 | 4252 MHz | 32.0 | 33.5 | 0 |
| +1200 | 4404 MHz | 30.5 | 39.5 | 0 |
| +1500 | 4551 MHz | 32.2 | 34.5 | 0 |

**Honest read: the overclock is worth ~nothing here, and this table overstates it.** Those rows are
separate server sessions, and the spread (±2–3 tok/s plus a slow thermal / warm-cache drift) is the
same size as the "gain". A matched A/B with the offsets alternated on a warm server gave
**+0: 29.45 / 32.34** vs **+900: 29.88 / 32.65** — about **+1.5% / +1.0%**, i.e. noise.

Same under Strata, measured properly:

| Strata on the 1070 | chat | code |
|---|---:|---:|
| mem +500 | 43.8 | 50.4 |
| mem stock | 43.6 | 50.3 |

Zero. The reason is structural: on 8 GB the card holds only ~1.2 GiB of experts and the rest stream
from host RAM, so the 1070's VRAM bandwidth is never the limiter. Nothing errored and nothing
corrupted at any offset — it simply doesn't buy throughput.

## Final numbers (cache 2000, share 0.99, t=10, mem +500)

| test | tok/s |
|---|---:|
| chat prompt, 256 tok (warm avg, 5 runs) | **33.6** |
| code prompt, 256 tok (warm avg, 5 runs) | **38.7** |
| long-form 800 tok, single run | 32.5 |
| draft acceptance (chat / code / long-form) | 83.1% / 89.4% / 65.9% |

Prefill is slow (~58 tok/s) because the whole expert set is being paged from RAM — this is a
decode-focused setup. First request after a server start is always the slowest (cold cache).

For reference, the 1660 Super gist hit 39.7 / 39.1 tok/s on a 6 GB card with DDR4-2133; the 1070 here
lands in the same band on code and a bit lower on chat, which fits its narrower memory bus and the
DDR4-2400 quad-channel host RAM feeding the experts.

## Files

- `run_qwen4_1070.sh` — launcher (`MOE_MIB`, `SHARE`, `THREADS`, `SPECN` env overrides)
- `bench5.py` — 5-run chat+code benchmark, prints warm averages and draft acceptance
- `outcheck.py` — greedy-output hash, for catching silent OC corruption
- `sweep.sh` — restart + benchmark one config
- `server*.log`, `clocks_*.txt` — raw logs from the sweeps

## Notes

- MTP head is from the 2026-12-07 upstream sync; same file the Strata drafter now uses.
- To reset the OC: `sudo nvidia-settings -a "[gpu:0]/GPUMemoryTransferRateOffsetAllPerformanceLevels=0"`.
- The offset does not survive a driver reload / reboot — re-apply it (or add it to a boot hook).

## Apples-to-apples vs the 1660 Super gist (2026-12-07)

Downloaded the gist's exact pair — `Chungulus/Qwen4-35B-A3B-Uncensored-MTP-GGUF`
(`…-Target-Q4_K_M.gguf` 35.5 GB + `mtp-…-Uncensored-Q8_0.gguf` 2.0 GB) — and ran their exact command
(`-ngl 99 -cmoe --moe-cache-mib 2000 --moe-cache-cpu-share 0.99 -c 2048 -ub 256 -b 256 --load-mode mmap`).
Same 2 prompts, 256 tokens, temp 0, fresh server, warm average of 4–5 reps.

| config | chat tok/s | code tok/s |
|---|---:|---:|
| their model, their flags (t6) | 31.7 | 34.3 |
| their model, t10 | 31.6 | 34.4 |
| their model, cache 3000 | 31.7 | 35.5 |
| their model, share 0.70 | 24.8 | 26.7 |
| their model, t20 | 22.4 | 25.6 |
| **their model, pure CPU (`-ngl 0`, cache 0)** | **13.7** | **14.2** |
| gist's result on the 1660 Super (their hardware) | 41.1 | 41.6 |

**The gap is the CPU, not the card.** Same model, same flags, ~31.7/34.4 vs their 41.1/41.6.
Thread count is irrelevant past 6 (6 ≈ 10, 20 collapses), a bigger cache buys ~1 tok/s on code, and
dropping the CPU share is a loss exactly as they reported. The decisive number is the pure-CPU run:
with every expert on the CPU we get 13.7/14.2 tok/s. Their i5-11600KF (Cypress Cove, ~4.8 GHz) is
~1.4× our i9-9820X (Skylake-X, 3.3 GHz base) per core on this integer matmul, so ~19/20 tok/s pure
CPU for them; our measured GPU multiplier is 2.3× (13.7 → 31.6), and 2.3 × 19 ≈ 44 ≈ their 41–42.

So: their 6 GB Turing card is not doing anything magic — it is a fixed ~2.3× multiplier on top of a
CPU that is 40% faster per core than ours. Our 2.3× advantage in host RAM bandwidth (quad-channel
DDR4-2400, 77 GB/s vs their 34 GB/s) is wasted because this workload is CPU-compute bound, not
memory-bandwidth bound. Swapping the CPU (or giving the same box a Rocket Lake / Zen 4 part) is the
only lever that moves this number materially; the 1070 itself is doing its share.

## Strata on the 1070 (2026-12-07)

The shipped engine (`q4lite-0.1.75-p100`) is built `-DCMAKE_CUDA_ARCHITECTURES=60` — P100 only.
`strings strata | grep -c sm_61` → **0**, so it cannot execute on GP104. No PTX either (no
`compute_61`), so the driver can't JIT it.

Rebuilt from `~/Projects/Strata-0.2.28` with `build-q4lite-sm61.sh` (copy of the p100 script, arch
changed to 61); nvcc reports `arch=compute_61,code=[compute_61,sm_61]`. 149 targets, 6 min.
Binary: `~/Projects/Strata-build/q4lite-0.1.75-sm61/strata` (`strata 0.1.75.0`, 59 sm_61 symbols).
Config: `~/.local/share/strata-qwen/strata-qwen-1070.json` (port 8091, `CUDA_VISIBLE_DEVICES=0`,
`--max-context 8192`, `--kv int8`, `--kv-resident 0`, `--vram-reserve-mib 256`, `--expert-cache auto`).

Engine log on the 1070: 16.25 GiB experts into host RAM, **779 experts / 1.24 GiB** GPU expert cache,
7.76 of 8 GB VRAM, 8K context, `--spec 3` + 2026-12-07 MTP drafter.

### The 2×2 (identical harness: 256 tokens, T=0, thinking off, 5-run warm avg)

| engine | GTX 1070 8 GB | 2× P100 32 GB |
|---|---:|---:|
| | chat / code | chat / code |
| llama.cpp b13046 (`--spec-draft-n-max 1`) | 33.6 / 38.7 | 47.5 / 49.3 |
| llama.cpp b13046 (`--spec-draft-n-max 3`) | — | 50.4 / 55.3 |
| **Strata 0.1.75 (`--spec 3`)** | **50.9 / 56.4** | **85.3 / 98.0** |

Strata is **+51% / +46%** on the 1070 and **+80% / +99%** on the P100 pair. (An earlier run of the same
1070 config came in at 44.2/50.3 — that measurement had the P100 engine running at the same time,
competing for host RAM and CPU threads. On a clean box it is 50.5/56.5 either way; `--ple-io mmap`
(50.9/56.4) and `--ple-io direct` (50.2/56.7) are identical, so the PLE I/O mode is not a lever.)

Where it comes from: speculation depth (llama.cpp gained +6%/+12% just going from 1 to 3 draft tokens),
the sm_60-tuned kernels (`SM60_PERF` +7.2%, `Q4_OPT` +7.3%) which llama.cpp has no equivalent of —
and note sm_60 has no DP4A, so ggml is on a generic dequant path there — plus pre-sliced native int8
expert blocks and direct-I/O PLE reads instead of walking 11.5 GB of CPU RAM per token.

### Host memory footprint (cgroup-verified)

| MemoryMax | peak RSS | chat / code |
|---|---:|---|
| 32 GB | 18.0 GiB | 50.9 / 56.4 |
| 20 GB | 16.4 GiB | — (runs fine) |
| 18 GB | 18.0 GiB | 35.5 / 40.2 (−30%) |
| uncapped | 18.1 GiB | 50.2 / 56.7 |

So the 1070 config needs **~18 GiB of host RAM**, and 32 GB leaves ~14 GiB of headroom for page cache.
Below ~20 GB the trunk/PLE mmap gets squeezed and throughput falls off a cliff (disk reads mid-token).
The 16.25 GiB of locked expert weights is the floor you can't tune away.

Draft acceptance: Strata 68.6% chat / 86.2% code (P100), llama.cpp 83–90% — Strata speculates deeper,
so each accepted token costs more drafts.

### Single vs dual P100 (llama.cpp, IQ4_XS, share 0.99, t10)

| config | chat | code |
|---|---:|---:|
| 1× P100, cache 7000 | 40.4 | 41.5 |
| 1× P100, cache 9000 | 45.9 | 43.6 |
| 1× P100, cache 11000 | 48.4 | 45.9 |
| 2× P100, cache 16000 | 47.7 | 49.2 |
| 2× P100, cache 24000 | 47.5 | 49.3 |
| 2× P100, cache 24000, spec 3 | 50.4 | 55.3 |

Cache size is the dominant term on Pascal — 7 GB → 40/41.5, 11 GB → 48.4/45.9 on a single card. Past
~11 GB per card the returns flatten; the second card mostly buys code.
