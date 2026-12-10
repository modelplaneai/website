"""Charts for the Transcribe 2 post, from the in-cluster sweep (sweep.py's JSON lines).

Usage: python3 blogcharts.py <outdir> <sweep-results.jsonl>

Writes:
  throughput.svg   audio hours transcribed per wall-clock hour on one L40S, by concurrent requests,
                   with p95 latency per request in a second panel on the same x axis
  cost.svg         dollars per audio hour: one L40S at its best measured throughput against
                   hosted speech-to-text list prices
  sweep.csv        one row per concurrency level
"""
import csv, json, math, sys
from pathlib import Path

INK, INK2, GRID, BG, ACCENT, MUTED = "#191919", "#666666", "#e6e6e6", "#ffffff", "#257de0", "#b3b3b3"
FONT = 'font-family="Inter, system-ui, sans-serif" font-size="13"'
# g6e.xlarge (1x L40S) Linux on-demand, us-east-1, from the AWS Price List API (effective 2026-12-01).
L40S_HOURLY = 1.861
# Hosted list prices per audio minute, from each provider's pricing page on 2026-12-10.
HOSTED = [
    ("Amazon Transcribe, batch", 0.006),
    ("OpenAI Whisper", 0.006),
    ("Deepgram Nova-3, multilingual", 0.0052),
    ("OpenAI gpt-transcribe", 0.0045),
    ("Deepgram Nova-3, English", 0.0043),
    ("OpenAI gpt-4o-mini-transcribe", 0.003),
]


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;")


def text(x, y, s, fill=INK2, anchor="start", size=13, weight=400):
    return f'<text x="{x:.1f}" y="{y:.1f}" fill="{fill}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}">{esc(s)}</text>'


def nice_ticks(v, n=4):
    """Round tick step (1, 2, 2.5 or 5 times a power of ten) giving at most n+1 ticks from 0 to cover v."""
    raw = v / n
    m = 10 ** math.floor(math.log10(raw))
    step = next(f * m for f in (1, 2, 2.5, 5, 10) if f * m >= raw)
    return [step * i for i in range(math.ceil(v / step - 1e-9) + 1)]


def panel(rows, key, y0, h, x, xs, label, fmt):
    ticks = nice_ticks(max(r[key] for r in rows) * 1.05)
    top = ticks[-1]
    Y = lambda v: y0 + h - v / top * h
    out = [text(70, y0 - 10, label, INK, size=13, weight=600)]
    for v in ticks:
        out.append(f'<line x1="70" x2="{xs[-1] + 20}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{GRID}"/>')
        out.append(text(62, Y(v) + 4, fmt(v), anchor="end"))
    pts = " ".join(f"{x(r):.1f},{Y(r[key]):.1f}" for r in rows)
    out.append(f'<polyline points="{pts}" fill="none" stroke="{ACCENT}" stroke-width="2" stroke-linejoin="round"/>')
    for r in rows:
        out.append(f'<circle cx="{x(r):.1f}" cy="{Y(r[key]):.1f}" r="4" fill="{ACCENT}" stroke="{BG}" stroke-width="2"/>')
    peak = max(rows, key=lambda r: r[key]) if key == "rtfx" else rows[-1]
    out.append(text(x(peak), Y(peak[key]) - 12, fmt(peak[key]), INK, "middle", weight=600))
    return out


def throughput(rows, out):
    W, H = 760, 560
    lo, hi = math.log2(rows[0]["concurrency"]), math.log2(rows[-1]["concurrency"])
    xs = [110 + (math.log2(r["concurrency"]) - lo) / (hi - lo) * (W - 180) for r in rows]
    x = lambda r: xs[rows.index(r)]
    best = max(rows, key=lambda r: r["rtfx"])
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" {FONT}>', f'<rect width="{W}" height="{H}" fill="{BG}"/>',
         text(70, 26, f"One L40S transcribes up to {best['rtfx']:,.0f} audio hours an hour", INK, size=15, weight=600),
         text(70, 46, "Cohere Transcribe 2 on vLLM, 28 FLEURS clips in 14 languages, requests sent from inside the cluster")]
    s += panel(rows, "rtfx", 90, 200, x, xs, "Audio hours transcribed per hour", lambda v: f"{v:,.0f}")
    s += panel(rows, "p95_s", 350, 140, x, xs, "p95 latency per request, seconds", lambda v: f"{v:.1f}" if v < 10 else f"{v:,.0f}")
    for r in rows:
        s.append(text(x(r), 516, r["concurrency"], anchor="middle"))
    s.append(text((xs[0] + xs[-1]) / 2, 544, "Requests in flight (log scale)", anchor="middle"))
    s.append("</svg>")
    (out / "throughput.svg").write_text("\n".join(s))


def cost(rows, out):
    best = max(rows, key=lambda r: r["rtfx"])
    ours, serial = L40S_HOURLY / best["rtfx"], L40S_HOURLY / rows[0]["rtfx"]
    bars = [(f"L40S, {best['concurrency']} requests in flight", ours, True),
            ("L40S, one request at a time", serial, True)] + [(n, p * 60, False) for n, p in sorted(HOSTED, key=lambda h: h[1])]
    W, rowh, x0, x1 = 760, 34, 250, 680
    H = 90 + rowh * len(bars) + 40
    ticks = nice_ticks(max(b[1] for b in bars) * 1.02)
    top = ticks[-1]
    X = lambda v: x0 + v / top * (x1 - x0)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" {FONT}>', f'<rect width="{W}" height="{H}" fill="{BG}"/>',
         text(20, 26, f"A busy L40S transcribes an audio hour for ${ours:.4f}, {min(b[1] for b in bars[2:]) / ours:,.0f}x under the cheapest hosted API", INK, size=15, weight=600),
         text(20, 46, f"Dollars per audio hour. L40S: g6e.xlarge, ${L40S_HOURLY}/hour on-demand. Hosted: list prices, 2026-12-10")]
    for v in ticks:
        s.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="70" y2="{H - 34}" stroke="{GRID}"/>')
        s.append(text(X(v), H - 16, f"${v:.2f}", anchor="middle"))
    for i, (name, v, mine) in enumerate(bars):
        y = 80 + i * rowh
        w = max(X(v) - x0, 3)
        s.append(text(x0 - 10, y + 17, name, INK if mine else INK2, "end", weight=600 if mine else 400))
        s.append(f'<rect x="{x0}" y="{y + 4}" width="{w:.1f}" height="{rowh - 12}" rx="4" fill="{ACCENT if mine else MUTED}"/>')
        s.append(text(x0 + w + 8, y + 17, f"${v:.4f}" if v < 0.01 else f"${v:.3f}" if mine else f"${v:.2f}", INK, weight=600 if mine else 400))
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
