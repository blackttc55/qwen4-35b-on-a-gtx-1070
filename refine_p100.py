#!/usr/bin/env python3
"""P100 refinement: decode-max (small context -> more expert cache) and prefill
at large contexts, which the 8 GB card cannot do at all.

usage: refine_p100.py <tier> <cache>:<pcie>:<q8>:<spec>:<ctx> [...]
       prefill_p100.py style probe follows automatically for the best arm.
"""
import json, os, sys
sys.path.insert(0, "/home/syndicatez790/Projects/llama1070")
import sweep_p100 as S

def make_cfg(tier, q, cache, pcie, q8, spec, ctx):
    cfg = json.load(open(S.TEMPLATE))
    cfg["model_name"] = q["model_name"] + " (Tesla P100, 1328/250W)"
    cfg["model"] = q["trunk"]
    cfg["tokenizer"] = f"{S.BASE}/{q['pack']}/tokenizer"
    cfg["log"] = f"{S.BASE}/engine-p100-{tier}.log"
    cfg["port"] = S.PORT
    cfg["env"]["STRATA_Q8_SM60"] = "1" if q8 else "0"
    cfg["env"]["CUDA_VISIBLE_DEVICES"] = S.GPU_UUID
    cfg.pop("aliases", None)
    a = cfg["args"]
    def setarg(flag, val):
        if flag in a:
            a[a.index(flag) + 1] = str(val)
        else:
            a.extend([flag, str(val)])
    for flag, val in (("--pack", f"{S.BASE}/{q['pack']}"), ("--native", q["trunk"]),
                      ("--native-dense-gguf", q["trunk"]), ("--ple-gguf", q["ple"]),
                      ("--expert-cache", cache), ("--pcie-frac", pcie), ("--spec", spec),
                      ("--max-context", ctx), ("--kv-resident", 32768 if ctx > 32768 else 0),
                      ("--prefill", 16384), ("--vram-reserve-mib", 640)):
        setarg(flag, val)
    path = f"{S.BASE}/strata-qwen-p100-{tier}-refine.json"
    json.dump(cfg, open(path, "w"), indent=1)
    return path

def main():
    tier = sys.argv[1]
    quants = json.load(open(os.path.expanduser("~/Downloads/qwen4-sweep/quants.json")))
    q = quants[tier]
    for spec in sys.argv[2:]:
        cache, pcie, q8, sp, ctx = spec.split(":")
        cache, q8, sp, ctx = int(cache), int(q8), int(sp), int(ctx)
        label = f"p100-{tier}-ref-c{cache}-p{pcie}-q{q8}-s{sp}-x{ctx}"
        cfg = make_cfg(tier, q, cache, pcie, q8, sp, ctx)
        S.say(f"--- arm {label}")
        p = S.start_engine(cfg)
        if p is None:
            S.say("    LOAD FAILED")
            continue
        g = S.gpu()
        chat, code, acc = S.bench(label)
        hit = S.cache_hit()
        g2 = S.gpu()
        S.stop_engine(p)
        rec = dict(card="P100", tier=tier, label=label, cache=cache, pcie=pcie, q8=q8, spec=sp, ctx=ctx,
                   ok=chat is not None, free_at_load=g["free"], chat=chat, code=code, acc=acc, hit=hit,
                   temp_peak=g2["temp"], sm=g2["sm"], pw=g2["pw"])
        S.say(f"    result: chat {chat} code {code} acc {acc} hit {hit} free {g['free']}")
        with open(S.RES, "a") as f:
            f.write(json.dumps(rec) + "\n")

if __name__ == "__main__":
    main()
