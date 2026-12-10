"""Charts for the Transcribe 2 post, from the in-cluster sweep (sweep.py's JSON lines).

Usage: python3 blogcharts.py <outdir> <sweep-results.jsonl>

Writes:
  throughput.svg   audio hours transcribed per hour against p95 latency per request on one L40S,
                   one point per number of requests in flight
  cost.svg         dollars per audio hour on a log scale: the L40S busy and one request at a time,
                   against hosted speech-to-text list prices
  sweep.csv        one row per concurrency level
Colors and fonts follow the Modelplane site (dark spruce surface, Outfit and Inter).
"""
import csv, json, math, sys
from pathlib import Path

PANEL, GRID, AXIS = "#00263C", "#21465E", "#2C5067"
INK, INK2, INK3 = "#FFFFFF", "#B0AFCC", "#8B8AAE"
OURS = "#AD7BFC"
SANS, DISPLAY, MONO = "Inter, -apple-system, 'Segoe UI', sans-serif", "Outfit, Inter, -apple-system, 'Segoe UI', sans-serif", "'DM Mono', ui-monospace, Menlo, monospace"
# g6e.xlarge (1x L40S) Linux on-demand, us-east-1, from the AWS Price List API (effective 2026-12-01).
L40S_HOURLY = 1.861
# Hosted list prices per audio minute, from each provider's pricing page on 2026-12-10.
HOSTED = [
    ("OpenAI gpt-4o-mini-transcribe", 0.003),
    ("Deepgram Nova-3, English", 0.0043),
    ("OpenAI gpt-transcribe", 0.0045),
    ("Deepgram Nova-3, multilingual", 0.0052),
    ("Amazon Transcribe, batch", 0.006),
    ("OpenAI Whisper", 0.006),
]


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;")


def t(x, y, s, fill=INK2, anchor="start", size=13, weight=400, family=SANS, extra=""):
    return (f'<text x="{x:.1f}" y="{y:.1f}" fill="{fill}" text-anchor="{anchor}" font-size="{size}" '
            f'font-weight="{weight}" font-family="{esc(family)}" {extra}>{esc(s)}</text>')


def head(W, H, title, sub):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{esc(SANS)}">',
            f'<rect width="{W}" height="{H}" fill="{PANEL}"/>',
            t(32, 44, title, INK, size=20, weight=600, family=DISPLAY),
            t(32, 68, sub, INK3, size=13)]


def nice_ticks(v, n=4):
    raw = v / n
    m = 10 ** math.floor(math.log10(raw))
    step = next(f * m for f in (1, 2, 2.5, 5, 10) if f * m >= raw)
    return [step * i for i in range(math.ceil(v / step - 1e-9) + 1)]


def throughput(rows, out):
    W, H = 820, 520
    L, R, T, B = 92, 770, 120, 440
    xt = nice_ticks(max(r["p95_s"] for r in rows) * 1.08)
    yt = nice_ticks(max(r["rtfx"] for r in rows) * 1.12, 5)
    X = lambda v: L + v / xt[-1] * (R - L)
    Y = lambda v: B - v / yt[-1] * (B - T)
    best = max(rows, key=lambda r: r["rtfx"])
    s = head(W, H, f"One L40S transcribes up to {best['rtfx']:,.0f} hours of audio an hour",
             "Cohere Transcribe 2 on vLLM. Each point holds a number of requests in flight for 90 s. No errors.")
    s.append(f'<defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1">'
             f'<stop offset="0" stop-color="{OURS}" stop-opacity="0.30"/><stop offset="1" stop-color="{OURS}" stop-opacity="0"/></linearGradient></defs>')
    for v in yt:
        s.append(f'<line x1="{L}" x2="{R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{GRID}"/>')
        s.append(t(L - 12, Y(v) + 4, f"{v:,.0f}", INK3, "end", 12, family=MONO))
    for v in xt:
        s.append(t(X(v), B + 22, f"{v:g} s", INK3, "middle", 12, family=MONO))
    s.append(f'<line x1="{L}" x2="{R}" y1="{B}" y2="{B}" stroke="{AXIS}" stroke-width="1.5"/>')
    s.append(t((L + R) / 2, B + 50, "p95 latency per request", INK2, "middle", 13))
    s.append(t(32, T - 22, "Audio hours transcribed per hour", INK2, "start", 13))
    pts = [(X(r["p95_s"]), Y(r["rtfx"])) for r in rows]
    path = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
    s.append(f'<path d="{path} L{pts[-1][0]:.1f},{B} L{pts[0][0]:.1f},{B} Z" fill="url(#fill)"/>')
    s.append(f'<path d="{path}" fill="none" stroke="{OURS}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')
    for (x, y), r in zip(pts, rows):
        hi = r is best
        s.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{7 if hi else 5}" fill="{OURS if hi else PANEL}" stroke="{OURS}" stroke-width="2.5"/>')
        lab = f"{r['concurrency']} in flight"
        if r["concurrency"] == 1:
            s.append(t(x + 14, y + 4, f"1 at a time: {r['rtfx']:,.0f}", INK2, "start", 12))
        elif hi:
            s.append(t(x, y - 36, f"{r['rtfx']:,.0f}", INK, "middle", 17, 600, family=DISPLAY))
            s.append(t(x, y - 18, lab, INK2, "middle", 12))
        elif r is rows[-1]:
            s.append(t(x, y + 28, lab, INK2, "end", 12))
            s.append(t(x, y + 44, "only adds queueing", INK3, "end", 12))
        else:
            s.append(t(x + 12, y + 20, lab, INK2, "start", 12))
    s.append("</svg>")
    (out / "throughput.svg").write_text("\n".join(s))


def cost(rows, out):
    best = max(rows, key=lambda r: r["rtfx"])
    ours, serial = L40S_HOURLY / best["rtfx"], L40S_HOURLY / rows[0]["rtfx"]
    hosted = [(n, p * 60) for n, p in HOSTED]
    cheapest = min(v for _, v in hosted)
    W, rowh, L, R, T = 820, 34, 300, 740, 118
    lo, hi = 0.001, 1.0
    X = lambda v: L + (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)) * (R - L)
    items = [("hdr", "SELF-HOSTED WITH MODELPLANE", 0),
             ("ours", f"L40S, {best['concurrency']} requests in flight", ours),
             ("ours", "L40S, one request at a time", serial),
             ("hdr", "HOSTED APIS, LIST PRICE", 0)] + [("hosted", n, v) for n, v in hosted]
    bottom = T + rowh * len(items)
    H = bottom + 50
    s = head(W, H, f"${ours:.4f} per audio hour on a busy L40S, {cheapest / ours:.0f}x below the cheapest API",
             f"Dollars per hour of audio, log scale. L40S: g6e.xlarge on-demand at ${L40S_HOURLY}/h. Hosted prices as of 2026-12-10.")
    for v, lab in [(0.001, "$0.001"), (0.01, "$0.01"), (0.1, "$0.10"), (1, "$1")]:
        s.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{T}" y2="{bottom}" stroke="{GRID}"/>')
        s.append(t(X(v), bottom + 22, lab, INK3, "middle", 12, family=MONO))
    y, pos = T, {}
    for kind, name, v in items:
        if kind == "hdr":
            s.append(t(32, y + 22, name, OURS if "SELF" in name else INK3, "start", 11, 600, extra='letter-spacing="1.2"'))
            y += rowh
            continue
        mine = kind == "ours"
        col = OURS if mine else INK3
        cy = y + 17
        s.append(t(32, cy + 5, name, INK if mine else INK2, "start", 13, 600 if mine else 400))
        s.append(f'<line x1="{L}" x2="{R}" y1="{cy}" y2="{cy}" stroke="{GRID}" stroke-opacity="0.6"/>')
        s.append(f'<circle cx="{X(v):.1f}" cy="{cy}" r="{7 if mine else 5.5}" fill="{col}" stroke="{PANEL}" stroke-width="2"/>')
        val = f"${v:.4f}" if v < 0.01 else (f"${v:.3f}" if mine else f"${v:.2f}")
        s.append(t(X(v) + 14, cy + 4, val, INK if mine else INK2, "start", 12, 600 if mine else 400, family=MONO))
        pos[name] = (X(v), cy)
        y += rowh
    # Bracket from our busy point to the cheapest hosted point.
    (x1, y1) = pos[items[1][1]]
    (x2, y2) = pos[[n for n, v in hosted if v == cheapest][0]]
    bx = x2 + 78
    s.append(f'<path d="M{x1 + 70:.1f},{y1} H{bx:.1f} V{y2} H{x2 + 60:.1f}" fill="none" stroke="{OURS}" stroke-opacity="0.65" stroke-width="1.5" stroke-dasharray="3 4"/>')
    s.append(t(bx + 10, (y1 + y2) / 2 + 8, f"{cheapest / ours:.0f}x", OURS, "start", 24, 700, family=DISPLAY))
    s.append("</svg>")
    (out / "cost.svg").write_text("\n".join(s))


def main():
    out, src = Path(sys.argv[1]), sys.argv[2]
    rows = [r for r in map(json.loads, open(src)) if "concurrency" in r]
    with open(out / "sweep.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) + ["usd_per_audio_hour"])
        w.writeheader()
        for r in rows:
            w.writerow({**r, "usd_per_audio_hour": round(L40S_HOURLY / r["rtfx"], 5)})
    throughput(rows, out)
    cost(rows, out)


if __name__ == "__main__":
    main()
