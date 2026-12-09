#!/bin/bash
# Prep a downloaded quant for Strata: hardlink the shared shard 2, build the
# trunk view, build the pack (+tokenizer), and register the tier in quants.json.
#   usage: prep-quant.sh <tier> <gguf-dir> <shard1> <subdir-name> [--iq1s-as-iq1m]
set -eu
TIER=${1:?tier}
DIR=${2:?gguf dir}
SHARD1=${3:?shard1 filename}
SUB=${4:?subdir}
EXTRA=${5:-}
BASE=$HOME/.local/share/strata-qwen
P=$BASE/venv/bin/python
T=$HOME/Projects/Strata-0.2.29/terminal
SHARED=$HOME/Downloads/qwen4-iq2s/sc117-iq2xs/Qwen4-35B-A3B-abliterated-UD-IQ2_XS-00002-of-00002.gguf
mkdir -p "$DIR/$SUB"
cd "$DIR/$SUB"

# shard 2: identical LFS blob (419b93856e79) across every tier in this family
S2=$(echo "$SHARD1" | sed 's/00001-of-00002/00002-of-00002/')
if [ ! -e "$S2" ]; then ln "$SHARED" "$S2" && echo "hardlinked shard 2 -> $S2"; fi

echo "=== $(date -Is) split $TIER"
"$P" "$T/tools/qwen4_split_gguf.py" --gguf "$SHARD1" --out trunk40.gguf $EXTRA 2>&1 | tail -3

echo "=== $(date -Is) pack $TIER"
"$P" "$T/tools/iq_pack.py" --gguf trunk40.gguf --out "$BASE/pack-qwen4-$TIER" \
  --experts-bin --compat-bf16 2>&1 | grep -E "tokenizer/|index.txt|conversions.json|experts.bin|compat-bf16|refus|error" | tail -8

echo "=== $(date -Is) register $TIER"
"$P" - "$TIER" "$PWD/trunk40.gguf" "$S2" "$BASE/pack-qwen4-$TIER" <<'EOF'
import json, sys, os
tier, trunk, ple, pack = sys.argv[1:5]
p = os.path.expanduser("~/Downloads/qwen4-sweep/quants.json")
q = json.load(open(p))
q[tier] = dict(model_name=f"Qwen4-35B-A3B-{'abliterated-' if 'abl' in pack else ''}{tier.upper()}",
               trunk=trunk, ple=ple, pack=os.path.basename(pack), cache_start=1600)
json.dump(q, open(p, "w"), indent=1)
print("registered", tier)
EOF
du -sh "$BASE/pack-qwen4-$TIER"
echo "=== $(date -Is) prep done $TIER"
