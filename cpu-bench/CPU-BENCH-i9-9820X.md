# CPU litany — i9-9820X baseline (2026-12-07)

Reference point for the planned Z790 / Core Ultra migration. Every metric here is one that actually
moves the Qwen4-35B-A3B MoE workload; anything that doesn't (SPECint, compile times) was deliberately
left out, because the model is bound by host-memory feeding, integer/vector matmul, and the PLE table.

**Machine:** i9-9820X (Skylake-X, 10C/20T), 4×16 GiB DDR4-2400 single-rank (76.8 GB/s theoretical),
AVX-512 F/DQ/CD/BW/VL (**no VNNI**), governor `schedutil`, pstate `passive`, 4.4 GHz all-core,
3.0 GHz mesh. Ubuntu-derived kernel, gcc 13/14, OpenBLAS 0.3.34.

## 1. Host memory (768 MiB working set, 64-byte nodes)

| threads | triad GB/s | copy GB/s | read GB/s | latency ns |
|---:|---:|---:|---:|---:|
| 1 | 13.9 | 13.4 | 6.6 | 95.2 |
| 4 | 31.0 | 29.0 | 23.0 | 96.5 |
| 10 | **37.1** | 35.0 | **44.2** | 96.5 |
| 20 | 36.0 | 32.8 | 40.6 | 96.4 |

Peaks at 10 threads (= physical cores); SMT adds nothing and costs a little. 37 GB/s triad against
76.8 GB/s theoretical is **48% of peak** — the single biggest number to beat on Z790/DDR5.

Latency ~95 ns. DDR5 at 8000 MT/s should land near **65–70 ns**; that matters more than bandwidth for
the scattered expert/PLE row fetches.

## 2. Vector math — OpenBLAS 2048² sgemm

| threads | 1 | 2 | 4 | 8 | 10 | 16 | 20 |
|---|---:|---:|---:|---:|---:|---:|---:|
| GFLOPS | 190 | 356 | 637 | **1038** | 856 | **1185** | 868 |

Single-core **190 GFLOPS** (fp32) / **91.6 GFLOPS** (fp64). Peak lands at 8–16 threads (~1.2 TFLOPS),
not 20 — SMT hurts. A modern P-core should roughly double single-thread sgemm; total will depend
entirely on core count.

## 3. Integer / SIMD

| test | MB/s |
|---|---:|
| zstd level 3 compress | 964 |
| AES-256-GCM | 4048 |
| SHA-256 | 504 |

These are the "is the integer SIMD path healthy" sanity checks. Notably this CPU has **no VNNI** —
AVX-512-VNNI and AVX-VNNI are both absent, so quantized int8 dot products fall back to
multiply-and-add. Any Arrow Lake / Zen 4+ part has AVX-VNNI (and Zen 4/5 have AVX-512), which the
`ggml` int8 paths can use — this is the quiet upgrade nobody benchmarks for.

## 4. The actual workload — llama.cpp CPU-only, 35B MoE

`llama-bench -m Qwen4-35B-A3B-…IQ4_XS -ngl 0 -p 128 -n 32`, 2 reps.

| threads | prefill tok/s | decode tok/s |
|---:|---:|---:|
| 1 | 60.1 | 2.6 |
| 4 | 62.4 | 7.6 |
| 10 | **61.8** | **9.4** |
| 20 | 54.7 | 7.3 |

Two things to carry into the Z790 comparison:

- **Decode scales with threads** — 2.6 → 9.4 tok/s, 3.6× from 1 to 10. This is the number the whole
  CPU-expert path rides on.
- **Prefill is flat** — 60→62 tok/s regardless of thread count. That is the 11.5 GB PLE table being
  walked serially per prompt token; it is *latency*, not compute, and it will not improve with more
  cores. It is also why `-t` has so little effect on prompt processing in every run this week.

SMT is a loss at 20 threads for both (−22% decode). Configure 10–16 threads, never 20.

## 5. Sustain — 5 min all-core `stress-ng --cpu-method matrixprod`

Clock hold **3.35–4.40 GHz**, average **4.35 GHz**, peak package temp **84 °C**, no throttle flags.
The 4.4 GHz all-core overclock holds under sustained load, which is the only reason the CPU-expert
path is as fast as it is.

## How to run the identical suite on the Z790 box

```sh
cd ~/Projects/llama1070/cpu-bench
gcc -O3 -march=native -fopenmp -o memlat memlat.c
python3 cpu_bench.py z790-i5-14600k      # ~7 min; writes CPU-BENCH-z790-*.md + JSON
```

Both artifacts are named by label, so the two runs sit side by side and diff cleanly. The numbers that
decide the migration, in order of how much they matter to this workload:

1. **llama.cpp decode tok/s at 10 threads** (the CPU-expert path; predicts the pure-CPU floor)
2. **triad GB/s** (feeds the expert stream when they don't fit on the GPU)
3. **latency ns** (scattered expert/PLE fetches)
4. single-thread sgemm (per-core quality)
5. VNNI presence (whether the int8 path has a fast lane at all)

Raw run data: `cpu-bench-i9-9820X-2026-12-07.json`, `blas-scaling.json`.
