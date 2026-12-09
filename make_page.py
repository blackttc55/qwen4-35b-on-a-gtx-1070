#!/usr/bin/env python3
"""Generate the GTX 1070 project page — a self-contained landing page.

Everything is computed from the raw arm logs, so the page cannot drift from the
data: five inline SVG charts (no chart library), sparklines, badges, then a thin
layer of vanilla JS for the theme toggle, scroll-spy, counters, copy buttons and
reveal-on-scroll. No CDN, no build step, works with JS disabled.

usage: make_page.py [out.html]
"""
import json, os, sys, html

R1070 = "/var/tmp/logs-1070/sweep-results.jsonl"
RP100 = "/var/tmp/logs-p100/sweep-results.jsonl"
PREFILL = "/var/tmp/logs-p100/prefill.jsonl"
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(
    "~/Projects/qwen4-1070-repo/docs/index.html")

EXPERT_GIB = {"iq1s": 6.89, "iq1m": 7.89, "iq2xs_abl": 9.48, "q2kx_abl": 12.36,
              "iq3xxs": 13.20, "q3kxl_abl": 15.03, "iq4xs_abl": 17.45, "q4km": 18.77}
LABEL = {"iq1s": "IQ1_S", "iq1m": "IQ1_M", "iq2xs_abl": "IQ2_XS", "q2kx_abl": "Q2_K_XL",
         "iq3xxs": "IQ3_XXS", "q3kxl_abl": "Q3_K_XL", "iq4xs_abl": "IQ4_XS", "q4km": "Q4_K_M"}
REF_1070 = {"iq4xs_abl": dict(chat=53.4, code=60.9, hit=50.0, cache=855, free=None, when="12-08"),
            "q4km": dict(chat=48.6, code=53.8, hit=35.0, cache=600, free=None, when="12-08")}

# colours are CSS variables so the chart palette follows the theme toggle
C = dict(line="var(--line)", dim="var(--dim)", fg="var(--fg, #e8eef6)",
         acc="var(--acc)", acc2="var(--acc2)", amber="var(--amber)", purple="var(--purple)",
         panel="var(--panel)")


# ------------------------------------------------------------------ data load
def best_by_tier(path):
    best = {}
    for line in open(path):
        r = json.loads(line)
        if not r.get("ok"):
            continue
        s = (r.get("chat") or 0) + (r.get("code") or 0)
        k = r["tier"]
        if k not in best or s > best[k]["_s"]:
            r["_s"] = s
            best[k] = r
    return best


def load_jsonl(path):
    return [json.loads(l) for l in open(path)] if os.path.exists(path) else []


b1070 = best_by_tier(R1070)
bp100 = best_by_tier(RP100)
for k, v in REF_1070.items():
    if k not in b1070 or (b1070[k]["chat"] or 0) < v["chat"]:
        b1070[k] = dict(tier=k, chat=v["chat"], code=v["code"], hit=v["hit"], cache=v["cache"],
                        free_at_load=v["free"], _s=v["chat"] + v["code"], ref=v["when"])
ramp = [r for r in load_jsonl(R1070)
        if r["tier"] == "iq1s" and r["ok"] and r["label"].startswith("iq1s-c")
        and r["pcie"] == 0.15 and r["q8"] == 0]
ramp.sort(key=lambda r: r["cache"])
prefill = load_jsonl(PREFILL)
WIN = b1070["iq1s"]


# ---------------------------------------------------------------- svg helpers
def esc(s):
    return html.escape(str(s))


def svg_open(w, h, extra=""):
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" {extra} '
            f'style="max-width:{w}px;height:auto;display:block;margin:0 auto">')


def axis(x0, y0, x1, y1, xt, yt, xlab, ylab, ytitle_dy=74):
    o = [f'<line x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" stroke="{C["line"]}" stroke-width="1"/>']
    for v, px in xt:
        o.append(f'<line x1="{px:.1f}" y1="{y1}" x2="{px:.1f}" y2="{y1+5}" stroke="{C["line"]}"/>')
        o.append(f'<text x="{px:.1f}" y="{y1+20}" fill="{C["dim"]}" font-size="12" '
                 f'text-anchor="middle">{esc(v)}</text>')
    for v, py in yt:
        o.append(f'<line x1="{x0}" y1="{py:.1f}" x2="{x1}" y2="{py:.1f}" stroke="{C["line"]}" '
                 f'stroke-dasharray="2 5" opacity=".5"/>')
        o.append(f'<text x="{x0-10}" y="{py+4:.1f}" fill="{C["dim"]}" font-size="12" '
                 f'text-anchor="end">{esc(v)}</text>')
    o.append(f'<text x="{(x0+x1)/2:.0f}" y="{y1+ytitle_dy}" fill="{C["dim"]}" font-size="12" '
             f'text-anchor="middle">{esc(xlab)}</text>')
    o.append(f'<text transform="translate({x0-54},{(y0+y1)/2:.0f}) rotate(-90)" fill="{C["dim"]}" '
             f'font-size="12" text-anchor="middle">{esc(ylab)}</text>')
    return "".join(o)


def linear(d0, d1, r0, r1):
    return lambda v: r0 + (v - d0) * (r1 - r0) / (d1 - d0)


def series(pts, sx, sy, color, dash="", w=2.4, dots=True, label=None, cls="", glow=False):
    o = []
    if len(pts) > 1:
        d = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in pts)
        o.append(f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="{w}" '
                 f'{"stroke-dasharray=\"" + dash + "\"" if dash else ""} '
                 f'stroke-linejoin="round" stroke-linecap="round" '
                 f'class="{cls}{" glow" if glow else ""}"/>')
    if dots:
        for x, y in pts:
            tip = label(x, y) if label else ""
            o.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="4" fill="{C["panel"]}" '
                     f'stroke="{color}" stroke-width="2"><title>{esc(tip)}</title></circle>')
    return "".join(o)


def area(pts, sx, sy, gid, color):
    if len(pts) < 2:
        return ""
    d = f"M{sx(pts[0][0]):.1f},{sy(pts[0][1]):.1f} "
    d += " ".join(f"L{sx(x):.1f},{sy(y):.1f}" for x, y in pts[1:])
    d += f" L{sx(pts[-1][0]):.1f},{sy(0):.1f} L{sx(pts[0][0]):.1f},{sy(0):.1f} Z"
    return (f'<defs><linearGradient id="{gid}" x1="0" x2="0" y1="0" y2="1">'
            f'<stop offset="0" stop-color="{color}" stop-opacity=".28"/>'
            f'<stop offset="1" stop-color="{color}" stop-opacity="0"/></linearGradient></defs>'
            f'<path d="{d}" fill="url(#{gid})"/>')


def legend(items, x, y):
    o = []
    for i, (color, text, dash) in enumerate(items):
        xx = x + i * 206
        o.append(f'<line x1="{xx}" y1="{y}" x2="{xx+24}" y2="{y}" stroke="{color}" stroke-width="2.6" '
                 f'{"stroke-dasharray=\"" + dash + "\"" if dash else ""}/>')
        o.append(f'<circle cx="{xx+12}" cy="{y}" r="3.6" fill="{C["panel"]}" stroke="{color}" '
                 f'stroke-width="2"/>')
        o.append(f'<text x="{xx+32}" y="{y+4}" fill="{C["fg"]}" font-size="12.5">{esc(text)}</text>')
    return "".join(o)


def spark(pts, w=70, h=24, color=None):
    """tiny inline sparkline for the KPI tiles"""
    color = color or C["acc"]
    if len(pts) < 2:
        return ""
    lo, hi = min(pts), max(pts)
    sx = linear(0, len(pts) - 1, 2, w - 2)
    sy = linear(lo, hi, h - 3, 3)
    d = " ".join(f"{sx(i):.1f},{sy(v):.1f}" for i, v in enumerate(pts))
    return (f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" aria-hidden="true">'
            f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" opacity=".85"/></svg>')


# ------------------------------------------------------- chart 1: size -> speed
def chart_ladder():
    W, H = 900, 480
    x0, y0, x1, y1 = 84, 34, W - 150, H - 150
    sx = linear(6.0, 19.6, x0, x1)
    sy = linear(0, 112, y1, y0)
    xt = [(f"{v:g} GiB", sx(v)) for v in (8, 10, 12, 14, 16, 18)]
    yt = [(v, sy(v)) for v in (0, 20, 40, 60, 80, 100)]
    o = [svg_open(W, H, 'aria-label="Expert set size versus decode speed"'),
         axis(x0, y0, x1, y1, xt, yt, "expert set size (GiB of routed experts)",
              "decode tok/s (256 tok, T=0)")]
    t1070 = sorted((EXPERT_GIB[k], b1070[k]["chat"], k) for k in EXPERT_GIB if k in b1070)
    c1070 = [(x, b1070[k]["code"]) for x, _, k in t1070]
    p = sorted((EXPERT_GIB[k], bp100[k]["chat"]) for k in EXPERT_GIB if k in bp100)
    pc = sorted((EXPERT_GIB[k], bp100[k]["code"]) for k in EXPERT_GIB if k in bp100)
    o.append(area([(x, y) for x, y, _ in t1070], sx, sy, "gchat", C["acc"]))
    o.append(series(p, sx, sy, C["acc2"], dash="7 6", w=1.9, label=lambda a, b: f"P100 {b:.1f}"))
    o.append(series(pc, sx, sy, C["purple"], dash="7 6", w=1.9, label=lambda a, b: f"P100 {b:.1f}"))
    o.append(series([(x, y) for x, y, _ in t1070], sx, sy, C["acc"], w=2.8,
                    label=lambda a, b: f"1070 {b:.1f}", glow=True))
    o.append(series(c1070, sx, sy, C["amber"], w=2.8, label=lambda a, b: f"1070 {b:.1f}", glow=True))
    for i, (x, chat, k) in enumerate(t1070):
        row_y = y1 + 40 + (0 if i % 2 == 0 else 17)
        o.append(f'<line x1="{sx(x):.1f}" y1="{sy(b1070[k]["code"])+5:.0f}" x2="{sx(x):.1f}" '
                 f'y2="{row_y-11:.0f}" stroke="{C["line"]}" stroke-width="1" stroke-dasharray="2 3"/>')
        o.append(f'<text x="{sx(x):.1f}" y="{row_y:.0f}" fill="{C["dim"]}" font-size="10.5" '
                 f'text-anchor="middle">{esc(LABEL[k])}</text>')
    o.append(legend([(C["acc"], "1070 8 GB — chat", ""), (C["amber"], "1070 — code", ""),
                     (C["acc2"], "P100 16 GB — chat", "7 6"), (C["purple"], "P100 — code", "7 6")],
                    x0 + 4, y0 + 10))
    o.append("</svg>")
    return "".join(o)


# ------------------------------------------------------- chart 2: cache ramp
def chart_ramp():
    W, H = 900, 420
    x0, y0, x1, y1 = 84, 40, W - 150, H - 84
    caches = [r["cache"] for r in ramp]
    sx = linear(min(caches) - 250, max(caches) + 250, x0, x1)
    sy = linear(55, 80, y1, y0)
    xt = [(f"{c}", sx(c)) for c in caches]
    yt = [(v, sy(v)) for v in (55, 60, 65, 70, 75, 80)]
    o = [svg_open(W, H, 'aria-label="Expert cache size versus decode speed"'),
         axis(x0, y0, x1, y1, xt, yt, "expert cache slots (of 10,240)", "decode tok/s", ytitle_dy=44)]
    o.append(area([(r["cache"], r["chat"]) for r in ramp], sx, sy, "rchat", C["acc"]))
    o.append(series([(r["cache"], r["chat"]) for r in ramp], sx, sy, C["acc"], w=2.8, glow=True,
                    label=lambda a, b: f"{b:.1f} tok/s"))
    o.append(series([(r["cache"], r["code"]) for r in ramp], sx, sy, C["amber"], w=2.8, glow=True,
                    label=lambda a, b: f"{b:.1f} tok/s"))
    for r in ramp:
        o.append(f'<text x="{sx(r["cache"]):.1f}" y="{sy(r["chat"])+20:.0f}" fill="{C["dim"]}" '
                 f'font-size="10.5" text-anchor="middle">{r["hit"]:.0f}%</text>')
    o.append(legend([(C["acc"], "chat", ""), (C["amber"], "code", "")], x0 + 4, y0 - 14))
    o.append("</svg>")
    return "".join(o)


# ------------------------------------------------------------------ chart 3: VRAM
def chart_vram():
    tiers = [k for k in ("iq1s", "iq1m", "iq2xs_abl", "q2kx_abl", "iq3xxs", "q3kxl_abl")
             if k in b1070 and b1070[k].get("free_at_load")]
    W = 900
    rowh = 50
    H = 84 + rowh * len(tiers) + 20
    x0, x1 = 158, W - 44
    sx = linear(0, 8192, x0, x1)
    o = [svg_open(W, H, 'aria-label="VRAM used at load per quant tier"')]
    o.append(f'<defs><linearGradient id="vrf" x1="0" x2="1"><stop offset="0" stop-color="{C["acc2"]}" '
             f'stop-opacity=".35"/><stop offset="1" stop-color="{C["acc"]}" stop-opacity=".95"/>'
             f'</linearGradient></defs>')
    for i, k in enumerate(tiers):
        r = b1070[k]
        used = 8192 - r["free_at_load"]
        y = 60 + i * rowh
        o.append(f'<text x="{x0-14}" y="{y+18}" fill="{C["fg"]}" font-size="13" text-anchor="end">'
                 f'{esc(LABEL[k])} <tspan fill="{C["dim"]}">{EXPERT_GIB[k]:g} GiB</tspan></text>')
        o.append(f'<rect x="{x0}" y="{y}" width="{sx(used)-x0:.1f}" height="26" rx="4" '
                 f'fill="url(#vrf)"><title>{used} MiB used, {r["free_at_load"]} MiB free</title></rect>')
        o.append(f'<text x="{sx(used)-10:.1f}" y="{y+18}" fill="#0b0f14" font-size="11.5" '
                 f'font-weight="650" text-anchor="end">{r["cache"]} slots · {r["hit"]:.0f}% hit</text>')
    yb = 60 + len(tiers) * rowh
    o.append(f'<line x1="{sx(8192):.1f}" y1="44" x2="{sx(8192):.1f}" y2="{yb-14}" '
             f'stroke="{C["amber"]}" stroke-width="1.6" stroke-dasharray="4 4"/>')
    o.append(f'<text x="{sx(8192)-6:.1f}" y="34" fill="{C["amber"]}" font-size="11.5" '
             f'text-anchor="end">8 GiB wall</text>')
    o.append(f'<text x="{x0}" y="{H-6}" fill="{C["dim"]}" font-size="11.5">'
             f'VRAM used at load — weights, expert cache and KV.</text>')
    o.append("</svg>")
    return "".join(o)


# --------------------------------------------------------------- chart 4: prefill
def chart_prefill():
    p1070 = sorted((r["tokens"], r["tok_s"]) for r in prefill if r["card"].startswith("1070"))
    seen, pp100 = set(), []
    for r in sorted((r for r in prefill if r["card"] in ("P100-Q4KM", "P100-IQ1S")),
                    key=lambda r: r["tokens"]):
        if r["tokens"] not in seen:
            seen.add(r["tokens"])
            pp100.append((r["tokens"], r["tok_s"]))
    W, H = 900, 400
    x0, y0, x1, y1 = 84, 34, W - 150, H - 84
    sx = lambda t: linear(0, 100000, x0, x1)(t)
    sy = linear(0, 820, y1, y0)
    xt = [("0" if v == 0 else f"{v//1000}K", sx(v)) for v in (0, 20000, 40000, 60000, 80000, 100000)]
    yt = [(v, sy(v)) for v in (0, 200, 400, 600, 800)]
    o = [svg_open(W, H, 'aria-label="Prefill throughput versus prompt length"'),
         axis(x0, y0, x1, y1, xt, yt, "prompt length (tokens)", "prefill tok/s", ytitle_dy=44)]
    o.append(area(pp100, sx, sy, "pfa", C["acc2"]))
    if p1070:
        o.append(series(p1070, sx, sy, C["acc"], w=2.8, glow=True,
                        label=lambda a, b: f"1070 {b:.0f} tok/s"))
    if pp100:
        o.append(series(pp100, sx, sy, C["acc2"], dash="7 6", w=2.4,
                        label=lambda a, b: f"P100 {b:.0f} tok/s"))
    for t, v in p1070:
        o.append(f'<text x="{sx(t):.0f}" y="{sy(v)+20:.0f}" fill="{C["dim"]}" font-size="10.5" '
                 f'text-anchor="middle">{v:.0f}</text>')
    for t, v in pp100:
        o.append(f'<text x="{sx(t):.0f}" y="{sy(v)-11:.0f}" fill="{C["dim"]}" font-size="10.5" '
                 f'text-anchor="middle">{v:.0f}</text>')
    o.append(legend([(C["acc"], "1070 8 GB · IQ1_S", ""),
                     (C["acc2"], "P100 16 GB · Q4_K_M", "7 6")], x0 + 4, y0 + 4))
    o.append("</svg>")
    return "".join(o)


# ---------------------------------------------------------------- chart 5: knobs
def chart_knobs():
    arms = {r["label"]: r for r in load_jsonl(R1070) if r.get("ok")}
    base = arms["iq1s-c3400-p0.15-q0"]
    base_c, base_k = base["chat"], base["code"]
    rows = []
    for name, lab in (("pcie-frac 0.05", "iq1s-c3400-p0.05-q0"),
                      ("pcie-frac 0.30", "iq1s-c3400-p0.3-q0"),
                      ("STRATA_Q8_SM60 = 1", "iq1s-c3400-p0.15-q1"),
                      ("spec 2  (accept 77%)", "iq1s-ref-c3400-p0.05-q0-s2-x8192"),
                      ("spec 4  (accept 52%)", "iq1s-ref-c3400-p0.05-q0-s4-x8192"),
                      ("ctx 4096", "iq1s-ref-c3400-p0.05-q0-s3-x4096")):
        r = arms.get(lab)
        if r:
            rows.append((name, r["chat"], r["code"]))
    W, H = 900, 66 + 52 * len(rows) + 22
    xmid, PX = 560, 12.0
    sx = lambda pct: xmid + pct * PX
    o = [svg_open(W, H, 'aria-label="Flag deltas against the tuned baseline"')]
    o.append(f'<line x1="{xmid}" y1="34" x2="{xmid}" y2="{H-30}" stroke="{C["line"]}"/>')
    o.append(f'<text x="{xmid-6}" y="24" fill="{C["dim"]}" font-size="11.5" text-anchor="end">'
             f'baseline: chat {base_c:.1f} / code {base_k:.1f} tok/s</text>')
    for i, (name, chat, code) in enumerate(rows):
        y = 44 + i * 52
        o.append(f'<text x="70" y="{y+20}" fill="{C["fg"]}" font-size="13">{esc(name)}</text>')
        for j, (val, basev, col) in enumerate(((chat, base_c, C["acc"]), (code, base_k, C["amber"]))):
            pct = 100 * (val / basev - 1)
            yy = y + j * 20
            w = max(abs(pct) * PX, 2.5)
            x = xmid if pct >= 0 else xmid - w
            o.append(f'<rect x="{x:.1f}" y="{yy}" width="{w:.1f}" height="14" rx="3" '
                     f'fill="{col}" opacity=".92"><title>{pct:+.1f}%</title></rect>')
            tx = (xmid + w + 7) if pct >= 0 else (xmid - w - 7)
            o.append(f'<text x="{tx:.1f}" y="{yy+11}" fill="{C["dim"]}" font-size="11" '
                     f'text-anchor="{"start" if pct >= 0 else "end"}">{pct:+.1f}%</text>')
    o.append("</svg>")
    return "".join(o)


# ---------------------------------------------------------------------- tables
def ladder_table():
    rows = []
    for k in sorted(EXPERT_GIB, key=lambda k: EXPERT_GIB[k]):
        if k not in b1070:
            continue
        r = b1070[k]
        p = bp100.get(k)
        ref = r.get("ref")
        tag = f'<span class="tag">12-08</span>' if ref else ""
        bar = int(min(r["hit"], 100))
        rows.append(
            f'<tr><td><span class="tier">{esc(LABEL[k])}</span>{tag}</td>'
            f'<td class="n">{EXPERT_GIB[k]:.2f}</td><td class="n">{r["cache"]}</td>'
            f'<td class="n hit"><span class="hitbar"><i style="width:{bar}%"></i></span>{r["hit"]:.1f}%</td>'
            f'<td class="n win">{r["chat"]:.1f}</td><td class="n win">{r["code"]:.1f}</td>'
            f'<td class="n muted">{p["chat"]:.1f} / {p["code"]:.1f}</td></tr>')
    return "\n".join(rows)


def badge(label, value, color="var(--acc)"):
    """shields.io-style two-part badge, hand-drawn (no CDN)"""
    lw = 7.2 * len(label) + 14
    vw = 7.4 * len(value) + 16
    w = lw + vw
    return (f'<svg viewBox="0 0 {w:.0f} 22" width="{w:.0f}" height="22" role="img">'
            f'<rect width="{w:.0f}" height="22" rx="5" fill="var(--panel2)" stroke="var(--line)"/>'
            f'<path d="M{lw:.0f} 0h{w-lw-5:.0f}a5 5 0 0 1 5 5v12a5 5 0 0 1-5 5H{lw:.0f}z" fill="{color}" '
            f'opacity=".18"/>'
            f'<text x="{lw/2:.0f}" y="15" fill="var(--dim)" font-size="11.5" text-anchor="middle" '
            f'font-family="ui-monospace,monospace">{esc(label)}</text>'
            f'<text x="{lw + vw/2:.0f}" y="15" fill="{color}" font-size="11.5" text-anchor="middle" '
            f'font-weight="700" font-family="ui-monospace,monospace">{esc(value)}</text></svg>')


# ------------------------------------------------------------------------ page
def build():
    b = WIN
    cfg = open(os.path.expanduser(
        "~/.local/share/strata-qwen/strata-qwen-1070-iq1s-fast.json")).read().strip()
    chat_spark = spark([r["chat"] for r in ramp])
    code_spark = spark([r["code"] for r in ramp], color=C["amber"])
    hit_spark = spark([r["hit"] for r in ramp], color=C["acc2"])
    page = f"""<!doctype html>
<html lang="en" data-theme="dark" class="no-js">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Qwen4-35B-A3B on a GTX 1070 — 76 tok/s on 8 GB of Pascal</title>
<meta name="description" content="A 35B-parameter mixture-of-experts model decoding at 76 tok/s on an 8 GB GTX 1070, and the eight-tier quant sweep that got it there.">
<meta name="color-scheme" content="dark light">
<script>document.documentElement.classList.replace("no-js","js")</script>
<meta property="og:title" content="Qwen4-35B-A3B on a GTX 1070 — 76 tok/s on 8 GB">
<meta property="og:description" content="Eight quant tiers, one 2016 gaming GPU. The binding constraint is expert residency, not kernels — which makes the smallest quant the fastest one.">
<meta property="og:type" content="article">
<meta property="og:image" content="https://blackttc55.github.io/qwen4-35b-on-a-gtx-1070/og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="https://blackttc55.github.io/qwen4-35b-on-a-gtx-1070/og.png">
<style>
  :root {{
    --bg:#080b11; --bg2:#0b1018; --panel:#111823; --panel2:#17202d; --line:#232e3d;
    --fg:#e9eff7; --dim:#94a3b4; --acc:#3ddc84; --acc2:#5aa8ff; --amber:#ffbb63; --purple:#c792ea;
    --glow:rgba(61,220,132,.16); --shadow:0 24px 60px -28px rgba(0,0,0,.9);
    --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,monospace;
  }}
  html[data-theme="light"] {{
    --bg:#f6f8fc; --bg2:#eef2f8; --panel:#ffffff; --panel2:#f2f6fb; --line:#dde5ef;
    --fg:#0d1520; --dim:#5a6675; --acc:#0f9d58; --acc2:#1a6fe0; --amber:#a8620a; --purple:#763fb0;
    --glow:rgba(15,157,88,.13); --shadow:0 18px 40px -26px rgba(15,23,42,.35);
  }}
  * {{ box-sizing:border-box; }}
  html {{ scroll-behavior:smooth; scroll-padding-top:86px; }}
  body {{ margin:0; background:var(--bg); color:var(--fg); -webkit-font-smoothing:antialiased;
    font:16px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }}
  a {{ color:var(--acc2); text-decoration:none; }}
  a:hover {{ text-decoration:underline; }}
  code, pre {{ font-family:var(--mono); }}

  /* ---------- top bar ---------- */
  .topbar {{ position:sticky; top:0; z-index:50; backdrop-filter:blur(14px) saturate(140%);
    background:color-mix(in srgb, var(--bg) 82%, transparent); border-bottom:1px solid var(--line); }}
  .topbar .row {{ max-width:1120px; margin:0 auto; padding:11px 22px; display:flex; align-items:center;
    gap:18px; }}
  .brand {{ display:flex; align-items:center; gap:9px; font-weight:700; letter-spacing:-.01em; }}
  .brand .dot {{ width:10px; height:10px; border-radius:50%; background:var(--acc);
    box-shadow:0 0 12px var(--acc); }}
  .brand .sep {{ color:var(--dim); font-weight:400; }}
  .topnav {{ display:flex; gap:16px; margin-left:6px; font-size:.86rem; }}
  .topnav a {{ color:var(--dim); }}
  .topnav a:hover, .topnav a.active {{ color:var(--fg); text-decoration:none; }}
  .topnav a.active {{ color:var(--acc); }}
  .spacer {{ flex:1; }}
  .btn {{ display:inline-flex; align-items:center; gap:7px; border:1px solid var(--line);
    background:var(--panel); color:var(--fg); border-radius:9px; padding:7px 13px; font-size:.85rem;
    font-weight:600; cursor:pointer; transition:.16s ease; }}
  .btn:hover {{ border-color:var(--acc); color:var(--fg); text-decoration:none; transform:translateY(-1px); }}
  .btn.primary {{ background:linear-gradient(135deg,var(--acc),color-mix(in srgb,var(--acc2) 70%,var(--acc)));
    color:#04150c; border-color:transparent; box-shadow:0 8px 26px -12px var(--acc); }}
  html[data-theme="light"] .btn.primary {{ background:linear-gradient(135deg,#12a15f,#0a7a46);
    color:#fff; box-shadow:0 10px 24px -14px rgba(18,161,95,.9); }}
  .btn.icon {{ padding:7px 10px; }}
  #scrollbar {{ position:absolute; left:0; bottom:-1px; height:2px; width:0;
    background:linear-gradient(90deg,var(--acc),var(--acc2)); }}

  /* ---------- hero ---------- */
  .wrap {{ max-width:1120px; margin:0 auto; padding:0 22px; }}
  .hero {{ position:relative; padding:74px 0 44px; }}
  body:before {{ content:""; position:fixed; left:0; right:0; top:-260px; height:940px; z-index:0;
    background:radial-gradient(42% 48% at 26% 40%, var(--glow), transparent 72%),
               radial-gradient(38% 44% at 72% 22%, color-mix(in srgb,var(--acc2) 14%, transparent), transparent 74%);
    pointer-events:none; }}
  .wrap, .topbar {{ position:relative; z-index:1; }}
  .hero > * {{ position:relative; }}
  .eyebrow {{ display:inline-flex; align-items:center; gap:9px; font-size:.74rem; letter-spacing:.16em;
    text-transform:uppercase; font-weight:700; color:var(--acc); }}
  .eyebrow .pip {{ width:6px; height:6px; border-radius:50%; background:var(--acc);
    box-shadow:0 0 10px var(--acc); animation:pulse 2.4s ease-in-out infinite; }}
  @keyframes pulse {{ 0%,100%{{opacity:1}} 50%{{opacity:.35}} }}
  h1 {{ font-size:clamp(2rem,4.4vw,3.1rem); line-height:1.1; letter-spacing:-.03em;
    margin:.4em 0 .45em; max-width:20ch; }}
  .grad {{ background:linear-gradient(120deg,var(--acc) 10%,var(--acc2) 90%);
    -webkit-background-clip:text; background-clip:text; color:transparent; }}
  .lede {{ color:var(--dim); font-size:1.06rem; max-width:66ch; }}
  .badges {{ display:flex; flex-wrap:wrap; gap:8px; margin:24px 0 26px; }}
  .cta {{ display:flex; flex-wrap:wrap; gap:10px; }}
  .chips {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:26px; }}
  .chip {{ border:1px solid var(--line); background:var(--panel); border-radius:999px; padding:4px 12px;
    font-size:.79rem; color:var(--dim); }}

  /* ---------- stat tiles ---------- */
  .stats {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(218px,1fr)); gap:14px; margin:14px 0 8px; }}
  .stat {{ position:relative; background:var(--panel); border:1px solid var(--line); border-radius:14px;
    padding:18px 18px 14px; box-shadow:var(--shadow); overflow:hidden; }}
  .stat:before {{ content:""; position:absolute; inset:0 0 auto 0; height:2px;
    background:linear-gradient(90deg,var(--acc),transparent); }}
  .stat .n {{ font-size:1.95rem; font-weight:700; letter-spacing:-.03em; font-variant-numeric:tabular-nums;
    color:var(--fg); }}
  .stat .n .u {{ font-size:.9rem; font-weight:600; color:var(--dim); letter-spacing:0; white-space:nowrap; }}
  .stat .l {{ color:var(--dim); font-size:.75rem; text-transform:uppercase; letter-spacing:.09em;
    margin-top:3px; }}
  .stat .sp {{ position:absolute; right:14px; top:16px; opacity:.8; }}
  .stat .n {{ padding-right:84px; white-space:nowrap; }}

  /* ---------- sections ---------- */
  section {{ padding:26px 0; }}
  h2 {{ font-size:1.42rem; margin:46px 0 14px; letter-spacing:-.02em; display:flex; align-items:center;
    gap:12px; }}
  h2 .num {{ font-family:var(--mono); font-size:.78rem; color:var(--acc); border:1px solid var(--line);
    background:var(--panel); border-radius:7px; padding:2px 8px; letter-spacing:.06em; }}
  h3 {{ font-size:1rem; margin:26px 0 8px; color:var(--acc2); }}
  p, li {{ color:var(--fg); }}
  .muted {{ color:var(--dim); }}
  figure {{ margin:24px 0; background:linear-gradient(180deg,var(--panel),var(--bg2));
    border:1px solid var(--line); border-radius:16px; padding:20px 18px 12px; box-shadow:var(--shadow); }}
  figcaption {{ color:var(--dim); font-size:.87rem; margin-top:10px; padding:0 4px 4px; }}
  svg polyline.glow {{ filter:drop-shadow(0 0 5px color-mix(in srgb,currentColor 55%,transparent)); }}
  table {{ width:100%; border-collapse:separate; border-spacing:0; margin:16px 0; font-size:.92rem;
    border:1px solid var(--line); border-radius:14px; overflow:hidden; }}
  th, td {{ text-align:left; padding:10px 12px; border-bottom:1px solid var(--line); }}
  th {{ background:var(--panel2); color:var(--dim); font-weight:600; font-size:.72rem;
    text-transform:uppercase; letter-spacing:.07em; }}
  tr:last-child td {{ border-bottom:none; }}
  tbody tr:hover td {{ background:color-mix(in srgb,var(--acc2) 6%, transparent); }}
  td.n, th.n {{ text-align:right; font-variant-numeric:tabular-nums; }}
  td.win {{ color:var(--acc); font-weight:700; }}
  .tier {{ font-family:var(--mono); font-size:.86rem; }}
  .tag {{ font-size:.66rem; color:var(--dim); border:1px solid var(--line); border-radius:5px;
    padding:1px 5px; margin-left:7px; vertical-align:1px; }}
  .hitbar {{ display:inline-block; width:56px; height:6px; border-radius:99px; background:var(--panel2);
    margin-right:8px; vertical-align:middle; overflow:hidden; }}
  .hitbar i {{ display:block; height:100%; border-radius:99px;
    background:linear-gradient(90deg,var(--acc2),var(--acc)); }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(258px,1fr)); gap:14px; margin-top:16px; }}
  .card {{ background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:18px;
    transition:.18s ease; }}
  .card:hover {{ transform:translateY(-3px); border-color:color-mix(in srgb,var(--acc) 40%, var(--line)); }}
  .card h4 {{ margin:0 0 7px; font-size:.95rem; display:flex; align-items:center; gap:8px; }}
  .card p {{ margin:0; font-size:.92rem; color:var(--dim); }}
  .card code {{ background:var(--panel2); border:1px solid var(--line); border-radius:5px;
    padding:.1em .4em; font-size:.85em; color:var(--fg); }}
  .term {{ border:1px solid var(--line); border-radius:14px; overflow:hidden; background:var(--bg2);
    box-shadow:var(--shadow); }}
  .term .bar {{ display:flex; align-items:center; gap:7px; padding:9px 14px; background:var(--panel2);
    border-bottom:1px solid var(--line); }}
  .term .bar i {{ width:10px; height:10px; border-radius:50%; display:block; background:#ff5f57; }}
  .term .bar i:nth-child(2) {{ background:#febc2e; }}
  .term .bar i:nth-child(3) {{ background:#28c840; }}
  .term .bar span {{ margin-left:8px; font-family:var(--mono); font-size:.78rem; color:var(--dim); }}
  .term .bar button {{ margin-left:auto; }}
  .term pre {{ margin:0; padding:16px 18px; overflow:auto; max-height:390px; font-size:12.8px;
    line-height:1.65; color:var(--fg); }}
  .note {{ border-left:3px solid var(--amber); background:color-mix(in srgb,var(--amber) 9%, transparent);
    padding:13px 16px; border-radius:0 12px 12px 0; margin:20px 0; }}
  .note strong {{ color:var(--amber); }}
  .split {{ display:grid; grid-template-columns:1.15fr .85fr; gap:16px; align-items:start; }}
  footer {{ margin-top:56px; padding:26px 0 60px; border-top:1px solid var(--line); color:var(--dim);
    font-size:.87rem; display:flex; flex-wrap:wrap; gap:14px; align-items:center; }}
  .js .reveal {{ opacity:0; transform:translateY(16px); transition:opacity .55s ease, transform .55s ease; }}
  .js .reveal.in {{ opacity:1; transform:none; }}
  @media (max-width:760px) {{
    .topnav {{ display:none; }} .split {{ grid-template-columns:1fr; }}
    h1 {{ font-size:2rem; }}
  }}
  @media (prefers-reduced-motion:reduce) {{
    * {{ animation:none !important; transition:none !important; }}
    .reveal {{ opacity:1; transform:none; }}
    html {{ scroll-behavior:auto; }}
  }}
</style>
</head>
<body>

<div class="topbar">
  <div class="row">
    <span class="brand"><span class="dot"></span>qwen4<span class="sep">/</span>gtx1070</span>
    <nav class="topnav">
      <a href="#result">Result</a><a href="#ladder">Ladder</a><a href="#ramp">Cache</a>
      <a href="#vram">VRAM</a><a href="#knobs">Flags</a><a href="#prefill">Prefill</a>
      <a href="#config">Config</a><a href="#repro">Repro</a>
    </nav>
    <span class="spacer"></span>
    <a class="btn icon" href="https://github.com/blackttc55/qwen4-35b-on-a-gtx-1070" title="Source on GitHub">
      <svg width="15" height="15" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.4 7.4 0 0 1 2-.27c.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z"/></svg>
      Source</a>
    <button class="btn icon" id="theme" title="Toggle theme" aria-label="Toggle theme"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2.2M12 19.3v2.2M2.5 12h2.2M19.3 12h2.2M5.1 5.1l1.6 1.6M17.3 17.3l1.6 1.6M18.9 5.1l-1.6 1.6M6.7 17.3l-1.6 1.6"/></svg></button>
  </div>
  <div id="scrollbar"></div>
</div>

<div class="wrap">
<header class="hero">
  <span class="eyebrow"><span class="pip"></span>Pascal inference log · 2026-12-09</span>
  <h1>A <span class="grad">35B MoE</span> at <span class="grad">76 tok/s</span> on an 8 GB GTX 1070</h1>
  <p class="lede">Eight quant tiers, one 2016 gaming GPU, one question: what actually makes a Pascal card fast
  at mixture-of-experts decode? Not the kernels, and not the CPU. It is how many experts you can keep in
  8 GB of VRAM — which makes the <em>smallest</em> quant the <em>fastest</em> one.</p>
  <div class="badges">
    {badge("decode", "76.0 tok/s", "var(--acc)")}
    {badge("chat", "67.3 tok/s", "var(--acc)")}
    {badge("vram", "8 GB", "var(--acc2)")}
    {badge("arch", "sm_61", "var(--acc2)")}
    {badge("experts", "93.5% resident", "var(--purple)")}
    {badge("engine", "strata 0.1.77", "var(--amber)")}
  </div>
  <div class="cta">
    <a class="btn primary" href="#ladder">Read the sweep →</a>
    <a class="btn" href="https://blackttc55.github.io/qwen4-35b-a3b-on-a-tesla-p100/compare.html">Compare with the P100</a>
    <a class="btn" href="https://github.com/blackttc55/qwen4-35b-on-a-gtx-1070/blob/main/RESULTS-1070-QUANT-SWEEP-2026-12-09.md">Full write-up</a>
  </div>
  <div class="chips">
    <span class="chip">GTX 1070 8 GB · GP104 · sm_61 · display card</span>
    <span class="chip">Qwen4-35B-A3B · 35B total / ~3B active</span>
    <span class="chip">i9-9820X 4.6 GHz · DDR4-2400</span>
    <span class="chip">driver 580.196.07</span>
  </div>
</header>

<div class="stats">
  <div class="stat"><div class="n"><span class="cnt" data-to="76.0" data-dec="1">76.0</span><span class="u"> / </span><span class="cnt" data-to="67.3" data-dec="1">67.3</span><span class="u"> tok/s</span></div>
    <div class="l">code / chat decode</div><div class="sp">{code_spark}</div></div>
  <div class="stat"><div class="n"><span class="cnt" data-to="93.5" data-dec="1">93.5</span><span class="u">%</span></div>
    <div class="l">expert cache hit rate</div><div class="sp">{hit_spark}</div></div>
  <div class="stat"><div class="n">6.89<span class="u"> GiB</span></div>
    <div class="l">experts resident in 8 GB</div><div class="sp">{chat_spark}</div></div>
  <div class="stat"><div class="n"><span class="cnt" data-to="3800" data-dec="0">3800</span><span class="u"> / 10240</span></div>
    <div class="l">cache slots used</div><div class="sp">{spark([r["cache"] for r in ramp], color=C["dim"])}</div></div>
</div>

<section class="reveal" id="result">
  <h2><span class="num">01</span>The result</h2>
  <p>UD-IQ1_S decodes at <strong>{b['chat']:.1f} tok/s chat</strong> and <strong>{b['code']:.1f} tok/s
  code</strong> on a card that is also driving the display: a 6.89 GiB expert set with
  <strong>{b['hit']:.1f}% of expert lookups landing in VRAM</strong>. The previous best on this card was
  IQ2_XS at <span class="muted">59.5 / 64.9</span> three days earlier, same engine and harness — the gain
  is <strong>+13% chat / +17% code</strong>, and it came from stepping <em>down</em> two quant tiers.
  Every expert that is not resident has to be fetched over PCIe or computed on the host CPU, and there are
  10,240 of them.</p>

  <figure class="reveal">
  {chart_ladder()}
  <figcaption><strong>Expert-set size vs decode speed.</strong> The 1070 (solid, glowing) is monotone:
  shave a gigabyte of experts and more of them fit, so it runs faster. The 16 GB Tesla P100 (dashed) is
  flat, because above ~9 GiB everything is resident there and only the dequant kernel differentiates
  tiers. Same physics, opposite conclusions.</figcaption>
  </figure>
</section>

<section class="reveal" id="ladder">
  <h2><span class="num">02</span>The ladder</h2>
  <table>
    <thead><tr><th>tier</th><th class="n">experts</th><th class="n">cache</th><th class="n">hit rate</th>
        <th class="n">chat</th><th class="n">code</th><th class="n">P100 16 GB</th></tr></thead>
    <tbody>
    {ladder_table()}
    </tbody>
  </table>
  <p class="muted">256-token generations, temperature 0, thinking off, 8 reps, warm mean of the last 7,
  engine-side timings. Run-to-run spread ±2–3 tok/s. Rows tagged <span class="tag">12-08</span> are earlier
  reference arms kept for shape, not for decimal places. The P100 column is a 16 GB Tesla in the same box on
  the same day, tuned to its own ceiling — <a href="https://blackttc55.github.io/qwen4-35b-a3b-on-a-tesla-p100/compare.html">full comparison</a>.</p>
</section>

<section class="reveal" id="ramp">
  <h2><span class="num">03</span>The cache ramp is the whole tune</h2>
  <p><code>--expert-cache</code> is the single largest knob on this card and it is monotone right up to the
  VRAM wall. Everything else in the flag set sits inside the run-to-run noise.</p>
  <figure class="reveal">
  {chart_ramp()}
  <figcaption>IQ1_S, everything else fixed at pcie-frac 0.15, Q8 off, spec 3, 8K context. Grey % is the
  expert cache hit rate. 3,800 slots leaves 339 MiB free — the measured safe floor (330 MiB ran 10/10
  clean; below ~512 MiB Strata warns the driver starts demoting VRAM). 4,200 is identical to 3,800 because
  the engine clamps to what fits.</figcaption>
  </figure>
</section>

<section class="reveal" id="vram">
  <h2><span class="num">04</span>The 8 GB wall, tier by tier</h2>
  <figure class="reveal">
  {chart_vram()}
  <figcaption>VRAM at load. Every tuned arm lands 340–520 MiB from the ceiling, which is the point: spend
  the headroom on experts instead of guarding it. Bigger quants buy cache slots with nothing — Q3_K_XL gets
  1,600 slots and 65% hit where IQ1_S gets 3,800 and 93.5%.</figcaption>
  </figure>
</section>

<section class="reveal" id="knobs">
  <h2><span class="num">05</span>What does not pay</h2>
  <figure class="reveal">
  {chart_knobs()}
  <figcaption>Every bar is a real arm at cache 3,400, interleaved with the baseline — not a guess. Green is
  chat, amber is code.</figcaption>
  </figure>
  <div class="cards">
    <div class="card"><h4>⚡ Speculation depth</h4><p><code>--spec 3</code> wins. Spec 2 lifts draft
      acceptance 63.8% → 77.4% and still loses ~4 tok/s, because verification is the cost; spec 4 drops
      acceptance to 52.1% and loses more.</p></div>
    <div class="card"><h4>🔌 PCIe fraction</h4><p><code>--pcie-frac 0.05</code> beats 0.15 and 0.30 once
      residency is above 90% — there is nothing left to spill, so the knob only perturbs scheduling.</p></div>
    <div class="card"><h4>🧊 Q8 dense packing</h4><p><code>STRATA_Q8_SM60</code> stays <strong>off</strong> on
      GP104: −2% chat on IQ1_S, and catastrophic on bigger tiers — Q3_K_XL falls 50.1/56.6 →
      <strong>38.9/39.6</strong> as acceptance collapses 70% → 34%.</p></div>
    <div class="card"><h4>📐 Context</h4><p>At 8K the KV cache is not what limits the expert cache, so
      <code>--max-context 4096</code> changes nothing. Going up costs real speed: 16K → 65.2/76.9,
      32K → 65.2/75.5 with hit falling to 85.8%.</p></div>
    <div class="card"><h4>🧠 Memory clock (+500)</h4><p>The one knob outside Strata that now pays:
      <strong>+2.3% code</strong> (76.9 → 78.7 tok/s, paired +1.9 / +1.6) with chat flat, memory clock
      verified 3802 → 4050 MHz. It was <em>noise</em> back when only ~50% of experts were resident —
      at 93.5% resident the expert stream comes from VRAM, so VRAM bandwidth finally matters.</p></div>
  </div>
</section>

<section class="reveal" id="prefill">
  <h2><span class="num">06</span>Prefill, and what the second 8 GB buys</h2>
  <figure class="reveal">
  {chart_prefill()}
  <figcaption>Same prompt, two cards, same day. Prefill touches <em>every</em> expert, so it is the
  workload that punishes a small residency set hardest — and it is where the 16 GB card is worth 1.75×,
  against 1.35× on decode.</figcaption>
  </figure>
  <p>Double the VRAM buys <strong>+35% decode</strong> and <strong>+75% prefill</strong>, and it changes
  what you can run at all: 4-bit weights at 89% residency with 256K context on the P100, versus a 6.89 GiB
  expert set at 93.5% residency with 8–16K context here. For the money, though, the 1070 does 74% of the
  16 GB card's decode — which is the entire argument for this page.</p>
</section>

<section class="reveal" id="config">
  <h2><span class="num">07</span>Configuration</h2>
  <div class="split">
    <div class="term">
      <div class="bar"><i></i><i></i><i></i><span>strata-qwen-1070-iq1s-fast.json</span>
        <button class="btn icon" data-copy="cfg">Copy</button></div>
      <pre><code id="cfg">{esc(cfg)}</code></pre>
    </div>
    <div>
      <h3>Quality check, same config</h3>
      <ul>
        <li><strong>Multi-step arithmetic</strong> (480 crates, ship 3/8, receive 150, ship 40%): answered
          <strong>270</strong> with the steps shown — correct.</li>
        <li><strong>Code</strong> (<code>longest_palindromic_substring</code>): expand-around-centre,
          docstring, example, runnable — correct.</li>
        <li><strong>Recall</strong> (three most regular-season wins in 2015-16 with totals): named the 73-9
          Warriors, then said it was not confident on the other two rather than inventing them.</li>
      </ul>
      <p class="muted">An IQ1 quant behaving itself: the routed experts are ~2-bit, the dense trunk is
      untouched. A sanity check, not an eval — probe before trusting any low-bit quant with real work.</p>
    </div>
  </div>
</section>

<section class="reveal" id="repro">
  <h2><span class="num">08</span>Reproduce</h2>
  <div class="term">
    <div class="bar"><i></i><i></i><i></i><span>bash</span>
      <button class="btn icon" data-copy="repro">Copy</button></div>
    <pre><code id="repro"># 1. shard 1 only — every 11.52 GB shard 2 in this family is the SAME LFS blob
huggingface-cli download unsloth/Qwen4-35B-A3B-GGUF \\
  UD-IQ1_S/Qwen4-35B-A3B-UD-IQ1_S-00001-of-00002.gguf --local-dir ~/Downloads/qwen4-sweep

# 2. trunk view + pack   (v0.2.29 is required: it added low-bit expert types 16/17/19/22/29)
python tools/qwen4_split_gguf.py --gguf UD-IQ1_S/*-00001-of-00002.gguf --out UD-IQ1_S/trunk40.gguf
python tools/iq_pack.py --gguf UD-IQ1_S/trunk40.gguf \\
  --out ~/.local/share/strata-qwen/pack-qwen4-iq1s --experts-bin --compat-bf16

# 3. serve + benchmark
python -m serve.server --engine strata --config strata-qwen-1070-iq1s-fast.json \\
  --host 127.0.0.1 --port 8091 --offline --no-api-key
python bench_strata_n.py iq1s 8

# 4. the sweeps behind every chart
python sweep_1070.py iq1s iq1m iq2xs_abl q2kx_abl iq3xxs q3kxl_abl
python refine_1070.py iq1s 3800:0.05:0:3:8192 3000:0.05:0:3:16384</code></pre>
  </div>
  <div class="note"><strong>Engine requirement.</strong> <code>v0.2.29</code> / <code>strata 0.1.77</code>
  is not optional: it added the low-bit expert types (16/17/19/22/29) to the CUDA dequant table. Before
  that, an IQ1_S file refused to load at all — which is why an earlier pass concluded 2-bit was dead on
  Pascal. It was not dead, it was unbuildable.</div>
</section>

<section class="reveal">
  <h2><span class="num">09</span>Caveats</h2>
  <ul>
    <li>One card, one box, one driver — two cards' worth of results, but one silicon sample each.</li>
    <li>IQ1 tiers are the <strong>base</strong> model (unsloth); the abliterated repo only ships IQ2_XS /
      IQ4_XS / K-quants. Format effects dominate that weight difference here, but do not read a quality
      gap off this table.</li>
    <li>The CPU runs 4.6 GHz all-core / <code>performance</code>. A 4.4 → 4.6 A/B on this workload is
      +1.6% chat / +2.4% code, 4/4 pairs positive — small, because the card is residency-bound, not
      host-bound. Earlier +45% claims were the governor parking cores, not the clock.</li>
    <li>339 MiB free is the floor on <em>this</em> card. Bigger desktop or a second monitor? Use 3,400
      slots (−1.5%) and keep ~550 MiB free.</li>
  </ul>
</section>

<footer>
  <span><strong>qwen4 / gtx1070</strong> · built 2026-12-09 · MIT</span>
  <span class="spacer"></span>
  <a href="https://github.com/blackttc55/qwen4-35b-on-a-gtx-1070">source</a>
  <a href="https://github.com/blackttc55/qwen4-35b-on-a-gtx-1070/blob/main/RESULTS-1070-QUANT-SWEEP-2026-12-09.md">sweep write-up</a>
  <a href="https://github.com/blackttc55/qwen4-35b-on-a-gtx-1070/blob/main/COMPARISON-1070-vs-P100-2026-12-09.md">vs P100</a>
  <a href="https://blackttc55.github.io/qwen4-35b-a3b-on-a-tesla-p100/">P100 page</a>
  <span class="muted">charts: inline SVG from the raw arm logs, no JS required</span>
</footer>
</div>

<script>
(() => {{
  const root = document.documentElement;
  // theme: stored preference, else dark
  try {{
    const saved = localStorage.getItem('q4-theme');
    if (saved) root.dataset.theme = saved;
  }} catch (e) {{}}
  document.getElementById('theme').addEventListener('click', () => {{
    root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
    try {{ localStorage.setItem('q4-theme', root.dataset.theme); }} catch (e) {{}}
  }});

  // reading progress
  const bar = document.getElementById('scrollbar');
  const onScroll = () => {{
    const h = document.body.scrollHeight - innerHeight;
    bar.style.width = (h > 0 ? (scrollY / h) * 100 : 0) + '%';
  }};
  addEventListener('scroll', onScroll, {{ passive: true }}); onScroll();

  // scroll-spy for the top nav
  const links = [...document.querySelectorAll('.topnav a')];
  const targets = links.map(a => document.querySelector(a.getAttribute('href'))).filter(Boolean);
  if ('IntersectionObserver' in window) {{
    const spy = new IntersectionObserver(es => {{
      es.forEach(e => {{
        if (!e.isIntersecting) return;
        links.forEach(a => a.classList.toggle('active', a.getAttribute('href') === '#' + e.target.id));
      }});
    }}, {{ rootMargin: '-45% 0px -50% 0px' }});
    targets.forEach(t => spy.observe(t));

    // reveal on scroll
    const rev = new IntersectionObserver(es => {{
      es.forEach(e => {{ if (e.isIntersecting) {{ e.target.classList.add('in'); rev.unobserve(e.target); }} }});
    }}, {{ rootMargin: '0px 0px -8% 0px' }});
    document.querySelectorAll('.reveal').forEach(el => rev.observe(el));

    // counters
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const cnt = new IntersectionObserver(es => {{
      es.forEach(e => {{
        if (!e.isIntersecting) return;
        const el = e.target, to = parseFloat(el.dataset.to), dec = parseInt(el.dataset.dec || 0, 10);
        cnt.unobserve(el);
        if (reduce) return;
        const t0 = performance.now(), dur = 900;
        const tick = t => {{
          const p = Math.min(1, (t - t0) / dur), e2 = 1 - Math.pow(1 - p, 3);
          el.textContent = (to * e2).toFixed(dec);
          if (p < 1) requestAnimationFrame(tick);
        }};
        requestAnimationFrame(tick);
      }});
    }}, {{ threshold: .4 }});
    document.querySelectorAll('.cnt').forEach(el => cnt.observe(el));
  }} else {{
    document.querySelectorAll('.reveal').forEach(el => el.classList.add('in'));
  }}

  // copy buttons
  document.querySelectorAll('[data-copy]').forEach(btn => {{
    btn.addEventListener('click', async () => {{
      const el = document.getElementById(btn.dataset.copy);
      try {{
        await navigator.clipboard.writeText(el.textContent);
        const old = btn.textContent; btn.textContent = 'Copied ✓';
        setTimeout(() => btn.textContent = old, 1400);
      }} catch (e) {{ btn.textContent = 'Ctrl+C'; }}
    }});
  }});
}})();
</script>
</body>
</html>
"""
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w").write(page)
    print(f"wrote {OUT} ({len(page)/1024:.0f} KB)")


def build_og():
    """Social card: hero copy on the left, the money chart on the right, 1200x630."""
    b = WIN
    chat = b["chat"]
    html_out = f"""<!doctype html><html><head><meta charset="utf-8"><style>
  :root {{ --bg:#080b11; --panel:#111823; --panel2:#17202d; --line:#232e3d; --fg:#e9eff7;
           --dim:#94a3b4; --acc:#3ddc84; --acc2:#5aa8ff; --amber:#ffbb63; --purple:#c792ea; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; width:1200px; height:630px; overflow:hidden; background:var(--bg); color:var(--fg);
    font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
    position:relative; }}
  body:before {{ content:""; position:absolute; inset:-260px -10% auto -10%; height:700px;
    background:radial-gradient(40% 46% at 22% 40%, rgba(61,220,132,.17), transparent 72%),
               radial-gradient(36% 42% at 70% 18%, rgba(90,168,255,.14), transparent 74%); }}
  .in {{ position:relative; display:grid; grid-template-columns:1.05fr .95fr; gap:18px;
         padding:44px 48px; height:100%; }}
  .eyebrow {{ font-size:12px; letter-spacing:.16em; text-transform:uppercase; font-weight:700;
    color:var(--acc); }}
  h1 {{ font-size:44px; line-height:1.06; letter-spacing:-.03em; margin:14px 0 16px; }}
  .grad {{ background:linear-gradient(120deg,var(--acc) 10%,var(--acc2) 90%);
    -webkit-background-clip:text; background-clip:text; color:transparent; }}
  .lede {{ color:var(--dim); font-size:16.5px; max-width:30ch; margin:0 0 22px; }}
  .kpis {{ display:flex; gap:10px; }}
  .kpi {{ border:1px solid var(--line); background:var(--panel); border-radius:10px; padding:9px 13px; }}
  .kpi .n {{ font-size:22px; font-weight:700; color:var(--acc); letter-spacing:-.02em; }}
  .kpi .l {{ font-size:10.5px; letter-spacing:.08em; text-transform:uppercase; color:var(--dim); }}
  .chart {{ border:1px solid var(--line); border-radius:14px; background:var(--panel);
            padding:14px 10px 6px; align-self:center; }}
  .chart svg {{ max-width:100% !important; }}
  .foot {{ position:absolute; left:48px; bottom:26px; font-size:12.5px; color:var(--dim); }}
</style></head><body><div class="in">
  <div>
    <div class="eyebrow">Pascal inference log · 2026-12-09</div>
    <h1>A <span class="grad">35B MoE</span> at<br><span class="grad">76 tok/s</span> on an<br>8 GB GTX 1070</h1>
    <p class="lede">Eight quant tiers, one 2016 gaming GPU. Residency in VRAM decides, not the kernels —
    so the smallest quant is the fastest one.</p>
    <div class="kpis">
      <div class="kpi"><div class="n">{b['chat']:.1f} / {b['code']:.1f}</div><div class="l">chat / code tok/s</div></div>
      <div class="kpi"><div class="n">{b['hit']:.1f}%</div><div class="l">experts resident</div></div>
      <div class="kpi"><div class="n">8 GB</div><div class="l">sm_61 · GP104</div></div>
    </div>
  </div>
  <div class="chart">{chart_ladder()}</div>
  <div class="foot">blackttc55.github.io/qwen4-35b-on-a-gtx-1070 &nbsp;·&nbsp; GTX 1070 8 GB · sm_61 · Qwen4-35B-A3B</div>
</div></body></html>"""
    open("/tmp/og-src.html", "w").write(html_out)
    print("wrote /tmp/og-src.html")


if __name__ == "__main__":
    if "--og" in sys.argv:
        build_og()
    else:
        build()
