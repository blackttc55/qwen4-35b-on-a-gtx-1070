#!/usr/bin/env python3
"""Refinement pass on the 1070 winner: push the expert cache past the ramp cap,
then check speculation depth and context, which trade VRAM and acceptance.

usage: refine_1070.py <tier> <cache>:<pcie>:<q8>:<spec>:<ctx> [...]
"""
import json, sys
sys.path.insert(0, "/home/syndicatez790/Projects/llama1070")
import sweep_1070 as S

def make_cfg(tier, q, cache, pcie, q8, spec, ctx):
    cfg = json.load(open(f"{S.BASE}/strata-qwen-1070-iq2xs-tunedab.json"))
    cfg["model_name"] = q["model_name"]
    cfg["model"] = q["trunk"]
    cfg["tokenizer"] = f"{S.BASE}/{q['pack']}/tokenizer"
    cfg["log"] = f"{S.BASE}/engine-1070-{tier}.log"
    cfg["env"]["STRATA_Q8_SM60"] = "1" if q8 else "0"
    a = cfg["args"]
    def setarg(flag, val):
        if flag in a:
            a[a.index(flag) + 1] = str(val)
        else:
            a.extend([flag, str(val)])
    for flag, val in (("--pack", f"{S.BASE}/{q['pack']}"), ("--native", q["trunk"]),
                      ("--native-dense-gguf", q["trunk"]), ("--ple-gguf", q["ple"]),
                      ("--expert-cache", cache), ("--pcie-frac", pcie),
                      ("--spec", spec), ("--max-context", ctx)):
        setarg(flag, val)
    path = f"{S.BASE}/strata-qwen-1070-{tier}-refine.json"
    json.dump(cfg, open(path, "w"), indent=1)
    return path

def main():
    tier = sys.argv[1]
    quants = json.load(open("/home/syndicatez790/Downloads/qwen4-sweep/quants.json"))
    q = quants[tier]
    best = None
    for spec in sys.argv[2:]:
        cache, pcie, q8, sp, ctx = spec.split(":")
        cache, q8, sp, ctx = int(cache), int(q8), int(sp), int(ctx)
        label = f"{tier}-ref-c{cache}-p{pcie}-q{q8}-s{sp}-x{ctx}"
        cfg = make_cfg(tier, q, cache, pcie, q8, sp, ctx)
        S.say(f"--- arm {label}")
        p = S.start_engine(cfg)
        if p is None:
            S.say("    LOAD FAILED")
            continue
        g = S.gpu()
        S.say(f"    loaded: vram used {g['used']} free {g['free']} temp {g['temp']}")
        chat, code, acc = S.bench(label)
        hit = S.cache_hit()
        g2 = S.gpu()
        S.stop_engine(p)
        rec = dict(tier=tier, label=label, cache=cache, pcie=pcie, q8=q8, spec=sp, ctx=ctx,
                   ok=chat is not None, free_at_load=g["free"], chat=chat, code=code,
                   acc=acc, hit=hit, temp_peak=g2["temp"], sm=g2["sm"])
        S.say(f"    result: chat {chat} code {code} acc {acc} hit {hit} free {g['free']}")
        with open(S.RES, "a") as f:
            f.write(json.dumps(rec) + "\n")
        if chat and (best is None or chat + code > best["chat"] + best["code"]):
            best = rec
    if best:
        S.say(f"=== REFINE BEST {best} ===")
        with open(S.BEST, "a") as f:
            f.write(json.dumps(best) + "\n")

if __name__ == "__main__":
    main()
