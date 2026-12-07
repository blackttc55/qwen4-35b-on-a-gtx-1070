#!/bin/sh
# Qwen4-35B-A3B (UD-IQ4_XS abliterated) on a single GTX 1070 8 GB, llama.cpp b13046.
# Hot-expert-cache recipe: all experts in host RAM, adaptive MoE cache on the card,
# most misses computed on the CPU. Tune with MOE_MIB / THREADS.
B=$HOME/.local/opt/llama.cpp/b13046/llama-b13046
M=$HOME/Downloads/qwen4-abl/UD-IQ4_XS/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf
D=$HOME/Downloads/qwen4-abl/MTP-20261207/mtp-Qwen4-35B-A3B-Q8_0.gguf
export LD_LIBRARY_PATH=$HOME/.local/opt/cuda-12.9.2/lib64
export CUDA_VISIBLE_DEVICES=2          # GTX 1070 (also drives the display)
exec "$B/llama-server" \
  -m "$M" \
  -md "$D" --spec-type draft-mtp -ngld 99 --spec-draft-n-max "${SPECN:-1}" \
  -ngl 99 -cmoe --moe-cache-mib "${MOE_MIB:-2000}" --moe-cache-cpu-share "${SHARE:-0.99}" \
  -ot per_layer_token_embd=CPU -fa on -c 2048 -ub 256 -b 256 \
  -t "${THREADS:-10}" -tb "${THREADS:-10}" --load-mode mmap -np 1 \
  --host 127.0.0.1 --port 8090
