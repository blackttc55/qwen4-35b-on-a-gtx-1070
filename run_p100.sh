#!/bin/sh
# Qwen4-35B-A3B on P100(s). DEVS=CUDA_VISIBLE_DEVICES value, MOE_MIB=cache size.
B=$HOME/.local/opt/llama.cpp/b13046/llama-b13046
M=$HOME/Downloads/qwen4-abl/UD-IQ4_XS/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf
D=$HOME/Downloads/qwen4-abl/MTP-20261207/mtp-Qwen4-35B-A3B-Q8_0.gguf
export LD_LIBRARY_PATH=$HOME/.local/opt/cuda-12.9.2/lib64
export CUDA_DEVICE_ORDER=PCI_BUS_ID
export CUDA_VISIBLE_DEVICES=${DEVS:-1}
exec "$B/llama-server" \
  -m "$M" -md "$D" --spec-type draft-mtp -ngld 99 --spec-draft-n-max "${SPECN:-1}" \
  -ngl 99 -cmoe --moe-cache-mib "${MOE_MIB:-9000}" --moe-cache-cpu-share "${SHARE:-0.99}" \
  -ot per_layer_token_embd=CPU -fa on -c 2048 -ub 256 -b 256 \
  -t "${THREADS:-10}" -tb "${THREADS:-10}" --load-mode mmap -np 1 \
  --host 127.0.0.1 --port 8090
