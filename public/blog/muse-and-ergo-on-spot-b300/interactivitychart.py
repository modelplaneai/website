"""Per-2-minute p90 interactivity (the speed 90% of requests stream at or above: 1000 / p90 inter-token latency) for Muse and Ergo.
Usage: python3 interactivitychart.py <muse.jsonl> <ergo.jsonl> <outdir>"""
import csv, json, sys
from pathlib import Path
B = 120
REF = 108.1  # InferenceX B300 Muse SGLang FP4 AgentX point at concurrency 38 (run 2026-11-21), p90 interactivity

def series(path):
    rows = [json.loads(l) for l in open(path)]
    p = [r for r in rows if r["metadata"].get("benchmark_phase") == "profiling" and not r.get("error")]
    v = lambda r, k: (r["metrics"].get(k) or {}).get("value")
    t0 = min(int(r["metadata"]["request_start_ns"]) for r in p)
    acc = {}
    for r in p:
        itl = v(r, "inter_token_latency")
        if itl:
            acc.setdefault(int((int(r["metadata"]["request_end_ns"]) - t0) / 1e9 // B), []).append(itl)
    out = []
    for b in range(max(acc)):  # drop the last, partial bucket
        x = sorted(acc.get(b, []))
        out.append(1000 / x[min(len(x) - 1, int(0.9 * len(x)))] if len(x) >= 10 else None)
    allx = sorted(i for xs in acc.values() for i in xs)
    return out, 1000 / allx[int(0.9 * len(allx))], 1000 / allx[len(allx) // 2]

(muse, mp90, mmed), (ergo, ep90, emed) = series(sys.argv[1]), series(sys.argv[2])
out = Path(sys.argv[3])
print(f"muse p90 {mp90:.1f} median {mmed:.1f}; ergo p90 {ep90:.1f} median {emed:.1f}")
n = max(len(muse), len(ergo))
with open(out / "interactivity-p90-2min.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["minute", "muse_p90_tok_s_per_user", "ergo_p90_tok_s_per_user"])
    for i in range(n):
        g = lambda s: "" if i >= len(s) or s[i] is None else round(s[i], 1)
        w.writerow([i * B // 60, g(muse), g(ergo)])
W, H, L, R, T, Bm = 860, 420, 70, 175, 50, 50
xmax, ymax = n * B / 60, 140
X = lambda m: L + m / xmax * (W - L - R)
Y = lambda y: T + (1 - y / ymax) * (H - T - Bm)
ink, ink2, grid = "#191919", "#666666", "#e6e6e6"
o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Inter, system-ui, sans-serif" font-size="13">',
     f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
     f'<text x="{L}" y="24" fill="{ink}" font-size="15" font-weight="600">p90 interactivity, two-minute bins: output tokens per second 90% of requests reach</text>']
for y in range(0, ymax + 1, 20):
    o.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(y)}" y2="{Y(y)}" stroke="{grid}"/>')
    o.append(f'<text x="{L - 8}" y="{Y(y) + 4}" text-anchor="end" fill="{ink2}">{y}</text>')
for m in range(0, int(xmax) + 1, 10):
    o.append(f'<text x="{X(m)}" y="{H - Bm + 18}" text-anchor="middle" fill="{ink2}">{m}</text>')
o.append(f'<text x="{(L + W - R) / 2}" y="{H - 10}" text-anchor="middle" fill="{ink2}">minutes into the run</text>')
o.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(REF)}" y2="{Y(REF)}" stroke="{ink2}" stroke-width="1.5" stroke-dasharray="5 4"/>')
o.append(f'<text x="{W - R + 8}" y="{Y(REF) + 4}" fill="{ink2}">InferenceX Muse, c38</text>')
lines = (("Muse, 4 GPUs", muse, "#257de0"), ("Ergo, 8 GPUs", ergo, "#f47230"))
ends = sorted([Y([v for v in s if v][-1]) + 4, k] for k, (_, s, _) in enumerate(lines))
for a, b in zip(ends, ends[1:]):
    if b[0] - a[0] < 16:
        mid = (a[0] + b[0]) / 2; a[0], b[0] = mid - 8, mid + 8
ends = {k: y for y, k in ends}
for k, (name, s, c) in enumerate(lines):
    pts = " ".join(f"{X((i + 0.5) * B / 60):.1f},{Y(v):.1f}" for i, v in enumerate(s) if v)
    o.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="2" stroke-linejoin="round"/>')
    i = max(i for i, v in enumerate(s) if v)
    o.append(f'<circle cx="{X((i + 0.5) * B / 60):.1f}" cy="{Y(s[i]):.1f}" r="4" fill="{c}" stroke="#fff" stroke-width="2"/>')
    o.append(f'<text x="{W - R + 12}" y="{ends[k]:.1f}" fill="{ink}">{name}</text>')
o.append("</svg>")
(out / "interactivity-p90.svg").write_text("\n".join(o))
