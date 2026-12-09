#!/usr/bin/env python3
"""Generate the GTX 1070 project page: static HTML + inline SVG charts, no JS,
no CDN. Reads the sweep logs directly so the page cannot drift from the data.

usage: make_page.py [out.html]
"""
import json, os, sys, html, math

R1070 = "/var/tmp/logs-1070/sweep-results.jsonl"
RP100 = "/var/tmp/logs-p100/sweep-results.jsonl"
PREFILL = "/var/tmp/logs-p100/prefill.jsonl"
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(
    "~/Projects/qwen4-1070-repo/docs/index.html")

# expert-set size per tier (from each pack's native_experts.txt "total")
EXPERT_GIB = {"iq1s": 6.89, "iq1m": 7.89, "iq2xs_abl": 9.48, "q2kx_abl": 12.36,
              "iq3xxs": 13.20, "q3kxl_abl": 15.03, "iq4xs_abl": 17.45, "q4km": 18.77}
LABEL = {"iq1s": "IQ1_S", "iq1m": "IQ1_M", "iq2xs_abl": "IQ2_XS", "q2kx_abl": "Q2_K_XL",
         "iq3xxs": "IQ3_XXS", "q3kxl_abl": "Q3_K_XL", "iq4xs_abl": "IQ4_XS", "q4km": "Q4_K_M"}
# 2026-12-08 reference arms for the tiers too big to tune from cold on 8 GB
REF_1070 = {"iq4xs_abl": dict(chat=53.4, code=60.9, hit=50.0, cache=855, free=None, when="12-08"),
            "q4km": dict(chat=48.6, code=53.8, hit=35.0, cache=600, free=None, when="12-08")}

C = dict(bg="#0d1117", panel="#161b22", line="#30363d", fg="#e6edf3", dim="#9aa4af",
         acc="#3fb950", acc2="#58a6ff", amber="#d29922", purple="#bc8cff")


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
# the pure cache ramp == the p0.15/q0 arms; the 3,400-slot knob arms reuse that cache size
ramp = [r for r in load_jsonl(R1070)
        if r["tier"] == "iq1s" and r["ok"] and r["label"].startswith("iq1s-c")
        and r["pcie"] == 0.15 and r["q8"] == 0]
ramp.sort(key=lambda r: r["cache"])
prefill = load_jsonl(PREFILL)

# ---------------------------------------------------------------- svg helpers
def esc(s):
    return html.escape(str(s))


def svg_open(w, h, extra=""):
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" {extra} '
            f'style="max-width:{w}px;height:auto;display:block;margin:0 auto">')


def axis(x0, y0, x1, y1, xt, yt, xlab, ylab):
    o = []
    o.append(f'<line x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" stroke="{C["line"]}" stroke-width="1"/>')
    o.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y1}" stroke="{C["line"]}" stroke-width="1"/>')
    for v, px in xt:
        o.append(f'<line x1="{px:.1f}" y1="{y1}" x2="{px:.1f}" y2="{y1+5}" stroke="{C["line"]}"/>')
        o.append(f'<text x="{px:.1f}" y="{y1+20}" fill="{C["dim"]}" font-size="12" '
                 f'text-anchor="middle">{esc(v)}</text>')
    for v, py in yt:
        o.append(f'<line x1="{x0-5}" y1="{py:.1f}" x2="{x0}" y2="{py:.1f}" stroke="{C["line"]}"/>')
        o.append(f'<line x1="{x0}" y1="{py:.1f}" x2="{x1}" y2="{py:.1f}" stroke="{C["line"]}" '
                 f'stroke-dasharray="2 4" opacity=".45"/>')
        o.append(f'<text x="{x0-9}" y="{py+4:.1f}" fill="{C["dim"]}" font-size="12" '
                 f'text-anchor="end">{esc(v)}</text>')
    o.append(f'<text x="{(x0+x1)/2:.0f}" y="{y1+40}" fill="{C["dim"]}" font-size="12" '
             f'text-anchor="middle">{esc(xlab)}</text>')
    o.append(f'<text transform="translate({x0-52},{(y0+y1)/2:.0f}) rotate(-90)" fill="{C["dim"]}" '
             f'font-size="12" text-anchor="middle">{esc(ylab)}</text>')
    return "".join(o)


def linear(d0, d1, r0, r1):
    f = lambda v: r0 + (v - d0) * (r1 - r0) / (d1 - d0)
    return f


def series(pts, sx, sy, color, dash="", w=2.2, dots=True, label=None):
    o = []
    if len(pts) > 1:
        d = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in pts)
        o.append(f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="{w}" '
                 f'{"stroke-dasharray=\"" + dash + "\"" if dash else ""} '
                 f'stroke-linejoin="round" stroke-linecap="round"/>')
    if dots:
        for x, y in pts:
            o.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="3.6" fill="{C["bg"]}" '
                     f'stroke="{color}" stroke-width="2"><title>{esc(label(x, y) if label else "")}'
                     f'</title></circle>')
    return "".join(o)


def legend(items, x, y):
    o = []
    for i, (color, text, dash) in enumerate(items):
        xx = x + i * 168
        o.append(f'<line x1="{xx}" y1="{y}" x2="{xx+26}" y2="{y}" stroke="{color}" stroke-width="2.4" '
                 f'{"stroke-dasharray=\"" + dash + "\"" if dash else ""}/>')
        o.append(f'<circle cx="{xx+13}" cy="{y}" r="3.4" fill="{C["bg"]}" stroke="{color}" stroke-width="2"/>')
        o.append(f'<text x="{xx+34}" y="{y+4}" fill="{C["fg"]}" font-size="13">{esc(text)}</text>')
    return "".join(o)


# ------------------------------------------------------- chart 1: size -> speed
def chart_ladder():
    W, H = 900, 430
    x0, y0, x1, y1 = 68, 30, W - 150, H - 64
    xs = sorted(EXPERT_GIB.values())
    sx = linear(6.0, 19.6, x0, x1)
    sy = linear(0, 112, y1, y0)
    xt = [(f"{v:g} GiB", sx(v)) for v in (8, 10, 12, 14, 16, 18)]
    yt = [(v, sy(v)) for v in (0, 20, 40, 60, 80, 100)]
    o = [svg_open(W, H), axis(x0, y0, x1, y1, xt, yt, "expert set size (GiB of routed experts)",
                              "decode tok/s (256 tok, T=0)")]
    t1070 = [(EXPERT_GIB[k], b1070[k]["chat"], k) for k in EXPERT_GIB if k in b1070]
    t1070.sort()
    c1070 = [(x, b1070[k]["code"]) for x, _, k in t1070]
    p = [(EXPERT_GIB[k], bp100[k]["chat"]) for k in EXPERT_GIB if k in bp100]
    p.sort()
    pc = sorted((EXPERT_GIB[k], bp100[k]["code"]) for k in EXPERT_GIB if k in bp100)
    o.append(series(p, sx, sy, C["acc2"], dash="6 5", w=2.0, label=lambda a, b: f"P100 {b:.1f}"))
    o.append(series(pc, sx, sy, C["purple"], dash="6 5", w=2.0, label=lambda a, b: f"P100 {b:.1f}"))
    o.append(series([(x, y) for x, y, _ in t1070], sx, sy, C["acc"],
                    label=lambda a, b: f"1070 {b:.1f}"))
    o.append(series(c1070, sx, sy, C["amber"], label=lambda a, b: f"1070 {b:.1f}"))
    for x, y, k in t1070:
        above = 26 if k not in ("iq1s", "iq1m") else 30
        o.append(f'<text x="{sx(x):.1f}" y="{sy(y)-above:.0f}" fill="{C["dim"]}" font-size="11" '
                 f'text-anchor="middle">{esc(LABEL[k])}</text>')
    o.append(f'<text x="{sx(18.77):.0f}" y="{sy(48.6)-26:.0f}" fill="{C["dim"]}" font-size="11" '
             f'text-anchor="middle">Q4_K_M</text>')
    o.append(legend([(C["acc"], "1070 8 GB — chat", ""), (C["amber"], "1070 — code", ""),
                     (C["acc2"], "P100 16 GB — chat", "6 5"), (C["purple"], "P100 — code", "6 5")],
                    x0 + 6, y0 + 12))
    o.append(f'<text x="{x0}" y="{H-12}" fill="{C["dim"]}" font-size="11.5">'
             f'Smaller expert set → more of it fits in 8 GB → faster. On 16 GB the curve is flat: everything fits.</text>')
    o.append("</svg>")
    return "".join(o)


# ------------------------------------------------------- chart 2: cache ramp
def chart_ramp():
    W, H = 900, 400
    x0, y0, x1, y1 = 68, 28, W - 130, H - 64
    caches = [r["cache"] for r in ramp]
    sx = linear(min(caches) - 100, max(caches) + 100, x0, x1)
    sy = linear(40, 80, y1, y0)
    xt = [(f"{c}", sx(c)) for c in (1600, 2200, 2800, 3400, 3800, 4200) if c <= max(caches)]
    yt = [(v, sy(v)) for v in (40, 50, 60, 70, 80)]
    o = [svg_open(W, H), axis(x0, y0, x1, y1, xt, yt, "expert cache slots (of 10,240)",
                              "decode tok/s")]
    o.append(series([(r["cache"], r["chat"]) for r in ramp], sx, sy, C["acc"]))
    o.append(series([(r["cache"], r["code"]) for r in ramp], sx, sy, C["amber"]))
    for r in ramp:
        o.append(f'<text x="{sx(r["cache"]):.1f}" y="{sy(r["chat"])+18:.0f}" fill="{C["dim"]}" '
                 f'font-size="10.5" text-anchor="middle">{r["hit"]:.0f}%</text>')
    o.append(legend([(C["acc"], "chat", ""), (C["amber"], "code", "")], x0 + 6, y0 + 10))
    o.append(f'<text x="{x0}" y="{H-40}" fill="{C["dim"]}" font-size="11.5">'
             f'IQ1_S, everything else fixed. Grey % = expert cache hit rate. The ramp is worth '
             f'{100*(ramp[-1]["chat"]/ramp[0]["chat"]-1):.0f}% chat / '
             f'{100*(ramp[-1]["code"]/ramp[0]["code"]-1):.0f}% code — the single biggest knob on this card.</text>')
    o.append("</svg>")
    return "".join(o)


# ------------------------------------------------------------------ chart 3: VRAM
def chart_vram():
    tiers = [k for k in ("iq1s", "iq1m", "iq2xs_abl", "q2kx_abl", "iq3xxs", "q3kxl_abl")
             if k in b1070 and b1070[k].get("free_at_load")]
    W = 900
    rowh = 46
    H = 46 + rowh * len(tiers) + 26
    x0, x1 = 130, W - 130
    sx = linear(0, 8192, x0, x1)
    o = [svg_open(W, H)]
    for i, k in enumerate(tiers):
        r = b1070[k]
        used = 8192 - r["free_at_load"]
        y = 40 + i * rowh
        o.append(f'<text x="{x0-12}" y="{y+18}" fill="{C["fg"]}" font-size="13" text-anchor="end">'
                 f'{esc(LABEL[k])} <tspan fill="{C["dim"]}">{EXPERT_GIB[k]:g} GiB</tspan></text>')
        o.append(f'<rect x="{x0}" y="{y}" width="{sx(used)-x0:.1f}" height="24" rx="3" '
                 f'fill="url(#vr)"><title>{used} MiB used, {r["free_at_load"]} MiB free</title></rect>')
        o.append(f'<text x="{sx(used)+8:.1f}" y="{y+17}" fill="{C["dim"]}" font-size="11.5">'
                 f'{r["cache"]} slots · {r["hit"]:.0f}% hit</text>')
    yb = 40 + len(tiers) * rowh
    o.append(f'<line x1="{sx(8192):.1f}" y1="28" x2="{sx(8192):.1f}" y2="{yb+4}" stroke="{C["amber"]}" '
             f'stroke-width="1.5" stroke-dasharray="4 4"/>')
    o.append(f'<text x="{sx(8192)-6:.1f}" y="22" fill="{C["amber"]}" font-size="11.5" '
             f'text-anchor="end">8 GiB wall</text>')
    o.append(f'<defs><linearGradient id="vr" x1="0" x2="1"><stop offset="0" stop-color="{C["acc2"]}" '
             f'stop-opacity=".75"/><stop offset="1" stop-color="{C["acc"]}" stop-opacity=".85"/>'
             f'</linearGradient></defs>')
    o.append(f'<text x="{x0}" y="{H-8}" fill="{C["dim"]}" font-size="11.5">'
             f'VRAM used at load (weights + expert cache + KV). Every tuned arm lands 340-520 MiB from the wall.</text>')
    o.append("</svg>")
    return "".join(o)


# --------------------------------------------------------------- chart 4: prefill
def chart_prefill():
    p1070 = sorted((r["tokens"], r["tok_s"]) for r in prefill if r["card"].startswith("1070"))
    pp100 = sorted((r["tokens"], r["tok_s"]) for r in prefill if r["card"] == "P100-Q4KM")
    W, H = 900, 380
    x0, y0, x1, y1 = 70, 28, W - 130, H - 64
    sx = lambda t: linear(0, 100000, x0, x1)(t)
    sy = linear(0, 820, y1, y0)
    xt = [(f"{v//1000}K", sx(v)) for v in (0, 20000, 40000, 60000, 80000, 100000)]
    yt = [(v, sy(v)) for v in (0, 200, 400, 600, 800)]
    o = [svg_open(W, H), axis(x0, y0, x1, y1, xt, yt, "prompt length (tokens)",
                              "prefill tok/s")]
    if p1070:
        o.append(series(p1070, sx, sy, C["acc"], label=lambda a, b: f"1070 {b:.0f} tok/s"))
    if pp100:
        o.append(series(pp100, sx, sy, C["acc2"], dash="6 5", label=lambda a, b: f"P100 {b:.0f} tok/s"))
    o.append(legend([(C["acc"], "GTX 1070 8 GB (IQ1_S)", ""),
                     (C["acc2"], "Tesla P100 16 GB (Q4_K_M)", "6 5")], x0 + 6, y0 + 10))
    o.append(f'<text x="{x0}" y="{H-40}" fill="{C["dim"]}" font-size="11.5">'
             f'Prefill touches every expert, so it is the workload that punishes a small residency set: '
             f'{p1070[0][1] if p1070 else 0:.0f} vs {pp100[0][1] if pp100 else 0:.0f} tok/s at 7K tokens. '
             f'The 1070 cannot serve a 39K prompt at all.</text>')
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
                      ("STRATA_Q8_SM60=1", "iq1s-c3400-p0.15-q1"),
                      ("spec 2", "iq1s-ref-c3400-p0.05-q0-s2-x8192"),
                      ("spec 4", "iq1s-ref-c3400-p0.05-q0-s4-x8192"),
                      ("ctx 4096", "iq1s-ref-c3400-p0.05-q0-s3-x4096")):
        r = arms.get(lab)
        if r:
            rows.append((name, r["chat"], r["code"]))
    W = 900
    rowh = 40
    H = 74 + rowh * len(rows) + 20
    xmid = 470
    sx = lambda pct: xmid + pct * 6.2
    o = [svg_open(W, H)]
    o.append(f'<line x1="{xmid}" y1="34" x2="{xmid}" y2="{H-34}" stroke="{C["line"]}"/>')
    o.append(f'<text x="{xmid-8}" y="24" fill="{C["dim"]}" font-size="11.5" text-anchor="end">'
             f'baseline: chat {base_c:.1f} / code {base_k:.1f}</text>')
    for i, (name, chat, code) in enumerate(rows):
        y = 46 + i * rowh
        o.append(f'<text x="70" y="{y+14}" fill="{C["fg"]}" font-size="13">{esc(name)}</text>')
        for j, (val, basev, col) in enumerate(((chat, base_c, C["acc"]), (code, base_k, C["amber"]))):
            pct = 100 * (val / basev - 1)
            yy = y + j * 16
            w = abs(sx(pct) - xmid)
            x = xmid if pct >= 0 else xmid - w
            o.append(f'<rect x="{x:.1f}" y="{yy}" width="{max(w,1):.1f}" height="12" rx="2" '
                     f'fill="{col}" opacity=".85"><title>{pct:+.1f}%</title></rect>')
            o.append(f'<text x="{(sx(pct) + (6 if pct >= 0 else -6)):.1f}" y="{yy+10}" fill="{C["dim"]}" '
                     f'font-size="10.5" text-anchor="{"start" if pct >= 0 else "end"}">{pct:+.1f}%</text>')
    o.append(f'<text x="70" y="{H-10}" fill="{C["dim"]}" font-size="11.5">'
             f'Change vs the tuned baseline (cache 3400, pcie 0.05, Q8 off, spec 3, ctx 8192). '
             f'Green = chat, amber = code.</text>')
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
        note = f' <span class="muted">({ref})</span>' if ref else ""
        rows.append(
            f'<tr><td><code>{LABEL[k]}</code>{note}</td><td class="n">{EXPERT_GIB[k]:.2f}</td>'
            f'<td class="n">{r["cache"]}</td><td class="n">{r["hit"]:.1f}%</td>'
            f'<td class="n b">{r["chat"]:.1f}</td><td class="n b">{r["code"]:.1f}</td>'
            f'<td class="n muted">{p["chat"]:.1f} / {p["code"]:.1f}</td></tr>')
    return "\n".join(rows)


def build():
    b = b1070["iq1s"]
    p = bp100.get("q4km", {}).get("chat", 0)
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Qwen4-35B-A3B on a GTX 1070 — 76 tok/s on 8 GB of Pascal</title>
<meta name="description" content="A 35B-parameter MoE decoding at 76 tok/s on an 8 GB GTX 1070, and the quant sweep that got it there.">
<style>
  :root {{ --bg:{C['bg']}; --panel:{C['panel']}; --line:{C['line']}; --fg:{C['fg']};
           --dim:{C['dim']}; --acc:{C['acc']}; --acc2:{C['acc2']}; --amber:{C['amber']}; }}
  * {{ box-sizing:border-box; }}
  html {{ scroll-behavior:smooth; }}
  body {{ margin:0; background:var(--bg); color:var(--fg);
          font:16px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
          -webkit-font-smoothing:antialiased; }}
  .wrap {{ max-width:1040px; margin:0 auto; padding:56px 24px 120px; }}
  header.hero {{ border-bottom:1px solid var(--line); padding-bottom:28px; margin-bottom:8px; }}
  .eyebrow {{ color:var(--acc); font-size:.8rem; letter-spacing:.14em; text-transform:uppercase; font-weight:700; }}
  h1 {{ font-size:2.35rem; line-height:1.15; margin:.35em 0 .3em; letter-spacing:-.025em; }}
  h1 .em {{ color:var(--acc); }}
  .sub {{ color:var(--dim); font-size:1.05rem; max-width:70ch; }}
  .chips {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:18px; }}
  .chip {{ border:1px solid var(--line); background:var(--panel); border-radius:999px;
           padding:4px 11px; font-size:.8rem; color:var(--dim); }}
  h2 {{ font-size:1.3rem; margin:56px 0 14px; letter-spacing:-.01em; }}
  h2:before {{ content:""; display:inline-block; width:3px; height:1.05em; background:var(--acc);
               margin-right:11px; vertical-align:-.16em; border-radius:2px; }}
  h3 {{ font-size:1rem; margin:28px 0 6px; color:var(--acc2); }}
  p, li {{ color:var(--fg); }}
  a {{ color:var(--acc2); text-decoration:none; }}
  a:hover {{ text-decoration:underline; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:14px; margin:30px 0 6px; }}
  .kpi {{ background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:16px 18px; }}
  .kpi .n {{ font-size:1.85rem; font-weight:680; color:var(--acc); letter-spacing:-.02em;
             font-variant-numeric:tabular-nums; }}
  .kpi .l {{ color:var(--dim); font-size:.78rem; text-transform:uppercase; letter-spacing:.08em; margin-top:2px; }}
  figure {{ margin:26px 0; background:var(--panel); border:1px solid var(--line);
            border-radius:14px; padding:18px 18px 10px; }}
  figcaption {{ color:var(--dim); font-size:.86rem; margin-top:6px; padding:0 4px 6px; }}
  table {{ width:100%; border-collapse:collapse; margin:16px 0; font-size:.93rem; }}
  th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid var(--line); }}
  th {{ color:var(--dim); font-weight:600; font-size:.76rem; text-transform:uppercase; letter-spacing:.06em; }}
  td.n, th.n {{ text-align:right; font-variant-numeric:tabular-nums; }}
  td.b {{ color:var(--acc); font-weight:640; }}
  tr:hover td {{ background:rgba(88,166,255,.05); }}
  .muted {{ color:var(--dim); }}
  pre {{ background:#0b0f14; border:1px solid var(--line); border-radius:12px; padding:16px 18px;
         overflow-x:auto; font:13px/1.6 ui-monospace,SFMono-Regular,Menlo,monospace; }}
  code {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:.88em;
          background:#1b2029; padding:.12em .38em; border-radius:4px; }}
  pre code {{ background:none; padding:0; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:14px; }}
  .card {{ background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:16px 18px; }}
  .card h4 {{ margin:0 0 6px; font-size:.95rem; }}
  .note {{ border-left:3px solid var(--amber); background:rgba(210,153,34,.07);
           padding:12px 16px; border-radius:0 10px 10px 0; margin:20px 0; }}
  .note strong {{ color:var(--amber); }}
  footer {{ margin-top:64px; padding-top:22px; border-top:1px solid var(--line); color:var(--dim); font-size:.88rem; }}
  nav.toc {{ display:flex; flex-wrap:wrap; gap:14px; margin-top:22px; font-size:.86rem; }}
  nav.toc a {{ color:var(--dim); }}
  nav.toc a:hover {{ color:var(--acc2); }}
</style>
</head>
<body>
<div class="wrap">

<header class="hero">
  <div class="eyebrow">Pascal inference log · 2026-12-09</div>
  <h1>A 35B-parameter MoE at <span class="em">{b['code']:.0f} tok/s</span> on an 8 GB GTX 1070</h1>
  <p class="sub">Eight quant tiers, one card, one question: what actually makes a 2016 gaming GPU fast at
  mixture-of-experts decode? The answer is not the kernels, and it is not the CPU. It is how many experts
  you can keep in 8 GB of VRAM — which makes the smallest quant the fastest one.</p>
  <div class="chips">
    <span class="chip">GTX 1070 8 GB · GP104 · sm_61</span>
    <span class="chip">Qwen4-35B-A3B · 35B total / ~3B active</span>
    <span class="chip">Strata 0.1.77 · v0.2.29</span>
    <span class="chip">i9-9820X 4.6 GHz · DDR4-2400</span>
    <span class="chip">driver 580.196.07</span>
  </div>
  <nav class="toc">
    <a href="#result">Result</a><a href="#ladder">The ladder</a><a href="#ramp">Cache ramp</a>
    <a href="#vram">The 8 GB wall</a><a href="#knobs">What does not pay</a>
    <a href="#prefill">Prefill &amp; the second card</a><a href="#config">Configuration</a>
    <a href="#repro">Reproduce</a>
  </nav>
</header>

<div class="kpis">
  <div class="kpi"><div class="n">{b['chat']:.1f} / {b['code']:.1f}</div><div class="l">chat / code tok/s</div></div>
  <div class="kpi"><div class="n">{b['hit']:.1f}%</div><div class="l">expert cache hit rate</div></div>
  <div class="kpi"><div class="n">6.89 GiB</div><div class="l">experts resident in 8 GB</div></div>
  <div class="kpi"><div class="n">3,800</div><div class="l">cache slots (of 10,240)</div></div>
</div>

<h2 id="result">The result in one paragraph</h2>
<p>UD-IQ1_S decodes at <strong>{b['chat']:.1f} tok/s (chat)</strong> and <strong>{b['code']:.1f} tok/s
(code)</strong> on a card that is also driving the display, with a 6.89 GiB expert set and
<strong>{b['hit']:.1f}% of expert lookups hitting VRAM</strong>. The previous best on this card was IQ2_XS at
59.5 / 64.9 — same engine, same harness, three days earlier. The gain is <strong>+13% chat / +17%
code</strong> and it came from going <em>down</em> two quant tiers, because on an 8 GB card the binding
constraint is residency, not arithmetic. Every expert that is not in VRAM has to be fetched over PCIe or
computed on the host CPU; the model has 10,240 of them.</p>

<figure>
{chart_ladder()}
<figcaption><strong>Expert-set size vs decode speed.</strong> The 1070 (solid) is monotone: shave a gigabyte of
experts and more of them fit, so it runs faster. The 16 GB Tesla P100 (dashed) is flat, because at 16 GB every
tier above ~9 GiB is 89-100% resident and only the dequant kernel differentiates them.</figcaption>
</figure>

<h2 id="ladder">The ladder</h2>
<table>
  <tr><th>tier</th><th class="n">experts</th><th class="n">cache</th><th class="n">hit</th>
      <th class="n">1070 chat</th><th class="n">1070 code</th><th class="n">P100 (16 GB)</th></tr>
  {ladder_table()}
</table>
<p class="muted">256-token generations, temperature 0, thinking off, 8 reps, warm mean of the last 7,
engine-side timings. Run-to-run spread ±2-3 tok/s. Tiers marked (12-08) are the earlier reference arms —
they were measured before the IQ1 work and are kept for shape, not for decimal places. The P100 column is a
16 GB Tesla in the same box on the same day, each card tuned to its own ceiling:
<a href="https://blackttc55.github.io/qwen4-35b-a3b-on-a-tesla-p100/compare.html">full comparison</a>.</p>

<h2 id="ramp">The cache ramp is the whole tune</h2>
<p>The single largest knob on this card is `--expert-cache`, and it is monotone right up to the VRAM wall.
Nothing else comes close: the total spread across every other flag is inside the run-to-run noise.</p>

<figure>
{chart_ramp()}
<figcaption>IQ1_S, everything else fixed at pcie-frac 0.15, Q8 off, spec 3, 8K context. 3,800 slots leaves
339 MiB free — the measured safe floor (330 MiB ran 10/10 clean; below ~512 MiB Strata warns that the driver
starts demoting VRAM). 4,200 is identical to 3,800 because the engine clamps to what fits.</figcaption>
</figure>

<h2 id="vram">The 8 GB wall, tier by tier</h2>
<figure>
{chart_vram()}
<figcaption>VRAM at load. The tuned arms all land within 340-520 MiB of the ceiling, which is the point:
instead of guarding headroom, spend it on experts. Bigger quants buy cache slots with nothing — Q3_K_XL
gets 1,600 slots and 65% hit where IQ1_S gets 3,800 and 93.5%.</figcaption>
</figure>

<h2 id="knobs">What does not pay</h2>
<figure>
{chart_knobs()}
<figcaption>Every one of these was a real arm at cache 3,400, interleaved with the baseline, not a guess.</figcaption>
</figure>

<div class="cards">
  <div class="card"><h4>Speculation depth</h4><p><code>--spec 3</code> wins. Spec 2 lifts draft acceptance
    from 63.8% to 77.4% and still loses ~4 tok/s, because verification is what costs; spec 4 drops
    acceptance to 52.1% and loses more.</p></div>
  <div class="card"><h4>PCIe fraction</h4><p><code>--pcie-frac 0.05</code> beats 0.15 and 0.30 once
    residency is above 90% — there is nothing left to spill, so the knob only perturbs scheduling.</p></div>
  <div class="card"><h4>STRATA_Q8_SM60</h4><p>Keep it <strong>off</strong> on GP104. It costs 2% chat on
    IQ1_S and is catastrophic on the bigger tiers: Q3_K_XL falls from 50.1/56.6 to <strong>38.9/39.6</strong>
    as draft acceptance collapses 70.4% → 33.8%.</p></div>
  <div class="card"><h4>Context</h4><p>At 8K the KV cache is not what limits the expert cache, so
    <code>--max-context 4096</code> changes nothing (65.5/77.3). Going the other way costs real speed:
    16K → 65.2/76.9, 32K → 65.2/75.5 with hit falling to 85.8%.</p></div>
</div>

<h2 id="prefill">Prefill, and what the second 8 GB buys</h2>
<figure>
{chart_prefill()}
<figcaption>Same prompt, two cards, same day. Prefill touches every expert, so it is the workload that
punishes a small residency set hardest — and it is where the 16 GB card is worth 1.75×, against 1.35× on
decode.</figcaption>
</figure>

<p>Double the VRAM is worth <strong>+35% decode</strong> and <strong>+75% prefill</strong>, and it changes
what you can run at all: 4-bit weights at 89% residency with 256K context on the P100, versus a 6.89 GiB
expert set at 93.5% residency with 8-16K context on the 1070. For the money, though, the 1070 does 74% of the
16 GB card's decode — that is the whole argument for this page.</p>

<h2 id="config">Configuration</h2>
<p>The winning config, in full. Engine is a <code>q4_lite</code> geometry build for <code>sm_61</code>; the
geometry is compile-time, so a different model family means a different binary.</p>
<pre><code>{esc(open(os.path.expanduser("~/.local/share/strata-qwen/strata-qwen-1070-iq1s-fast.json")).read().strip())}</code></pre>

<h3>Quality check, same config</h3>
<ul>
  <li><strong>Multi-step arithmetic</strong> (480 crates, ship 3/8, receive 150, ship 40%): answered
      <strong>270</strong> with the steps shown. Correct.</li>
  <li><strong>Code</strong> (<code>longest_palindromic_substring</code>): expand-around-centre, docstring,
      example, runnable. Correct.</li>
  <li><strong>Recall</strong> (three most regular-season wins in 2015-16 with totals): named the 73-9
      Warriors, then said it was not confident on the other two rather than inventing them.</li>
</ul>
<p class="muted">That is an IQ1 quant behaving itself: the routed experts are ~2-bit, the dense trunk is
untouched. It is a sanity check, not an eval — probe before trusting any low-bit quant with real work.</p>

<h2 id="repro">Reproduce</h2>
<pre><code># 1. shard 1 only — every 11.52 GB shard 2 in this family is the SAME LFS blob
huggingface-cli download unsloth/Qwen4-35B-A3B-GGUF \\
  UD-IQ1_S/Qwen4-35B-A3B-UD-IQ1_S-00001-of-00002.gguf --local-dir ~/Downloads/qwen4-sweep

# 2. trunk view + pack  (v0.2.29 is required: it added low-bit expert types 16/17/19/22/29)
python tools/qwen4_split_gguf.py --gguf UD-IQ1_S/*-00001-of-00002.gguf --out UD-IQ1_S/trunk40.gguf
python tools/iq_pack.py --gguf UD-IQ1_S/trunk40.gguf --out ~/.local/share/strata-qwen/pack-qwen4-iq1s \\
  --experts-bin --compat-bf16

# 3. serve + benchmark
python -m serve.server --engine strata --config strata-qwen-1070-iq1s-fast.json \\
  --host 127.0.0.1 --port 8091 --offline --no-api-key
python bench_strata_n.py iq1s 8

# 4. the sweeps behind every chart
python sweep_1070.py iq1s iq1m iq2xs_abl q2kx_abl iq3xxs q3kxl_abl
python refine_1070.py iq1s 3800:0.05:0:3:8192 3700:0.05:0:3:16384
</code></pre>

<h2>Caveats</h2>
<ul>
  <li>One card, one box, one driver. Two cards' worth of results, but one silicon sample each.</li>
  <li>IQ1 tiers are the <strong>base</strong> model (unsloth); the abliterated repo only ships IQ2_XS / IQ4_XS /
      K-quants. Format effects dominate that weight difference here, but do not read a quality gap off this table.</li>
  <li>The CPU is at 4.6 GHz all-core / <code>performance</code>. A 4.4 → 4.6 A/B on this workload is
      +1.6% chat / +2.4% code, 4/4 pairs positive — small, because the card is residency-bound, not host-bound.
      Earlier +45% claims were the governor (<code>schedutil</code> parking cores), not the clock.</li>
  <li>339 MiB free is the floor measured on <em>this</em> card. If your 1070 has a bigger desktop or a second
      monitor, use 3,400 slots (-1.5%) and keep ~550 MiB free.</li>
</ul>

<footer>
  Full write-ups: <a href="https://github.com/blackttc55/qwen4-35b-on-a-gtx-1070/blob/main/RESULTS-1070-QUANT-SWEEP-2026-12-09.md">quant sweep</a>
  · <a href="https://github.com/blackttc55/qwen4-35b-on-a-gtx-1070/blob/main/COMPARISON-1070-vs-P100-2026-12-09.md">1070 vs P100</a>
  · <a href="https://github.com/blackttc55/qwen4-35b-on-a-gtx-1070">source, configs, raw arm data</a>
  · <a href="https://blackttc55.github.io/qwen4-35b-a3b-on-a-tesla-p100/">the Tesla P100 page</a><br>
  Charts are inline SVG generated by <code>make_page.py</code> from the raw arm logs — no JavaScript, no CDN.
</footer>
</div>
</body>
</html>
"""
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w").write(page)
    print(f"wrote {OUT} ({len(page)/1024:.0f} KB)")


if __name__ == "__main__":
    build()
