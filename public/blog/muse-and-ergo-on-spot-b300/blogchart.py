"""Per-minute AgentX throughput per GPU for Muse and Ergo, as an SVG chart and a CSV.
Usage: python3 blogchart.py <muse.jsonl> <ergo.jsonl> <outdir>
Each request's input+output tokens are spread evenly over its start..end span, then summed per 2-minute bucket."""
import csv, json, sys
from pathlib import Path

B = 120  # seconds per bucket
REF = 47916  # InferenceX B300 Muse SGLang FP4 AgentX point at concurrency 38 (run 2026-11-21), total tok/s per chip


def series(path, gpus):
    rows = [json.loads(l) for l in open(path)]
    p = [r for r in rows if r["metadata"].get("benchmark_phase") == "profiling" and not r.get("error")]
    v = lambda r, k: (r["metrics"].get(k) or {}).get("value") or 0
    t0 = min(int(r["metadata"]["request_start_ns"]) for r in p) / 1e9
    acc = {}
    for r in p:
        s = int(r["metadata"]["request_start_ns"]) / 1e9 - t0
        e = max(int(r["metadata"]["request_end_ns"]) / 1e9 - t0, s + 1e-3)
        rate = (v(r, "input_sequence_length") + v(r, "output_sequence_length")) / (e - s)
        b = int(s // B)
        while b * B < e:
            lo, hi = max(s, b * B), min(e, (b + 1) * B)
            acc[b] = acc.get(b, 0) + rate * (hi - lo)
            b += 1
    n = max(acc)  # drop the last, partial bucket
    return [acc.get(i, 0) / B / gpus for i in range(n)]


muse, ergo = series(sys.argv[1], 4), series(sys.argv[2], 8)
out = Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
n = max(len(muse), len(ergo))
with open(out / "throughput-2min.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["minute", "muse_tok_s_per_gpu", "ergo_tok_s_per_gpu"])
    for i in range(n):
        w.writerow([i * B // 60, round(muse[i]) if i < len(muse) else "", round(ergo[i]) if i < len(ergo) else ""])

W, H, L, R, T, Bm = 820, 420, 70, 150, 50, 50
xmax = n * B / 60; ymax = 60000
X = lambda m: L + m / xmax * (W - L - R)
Y = lambda y: T + (1 - y / ymax) * (H - T - Bm)
ink, ink2, grid = "#191919", "#666666", "#e6e6e6"
o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Inter, system-ui, sans-serif" font-size="13">',
     f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
     f'<text x="{L}" y="24" fill="{ink}" font-size="15" font-weight="600">Estimated input + output tokens per second per GPU, two-minute bins, SemiAnalysis AgentX</text>']
for y in range(0, ymax + 1, 10000):
    o.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(y)}" y2="{Y(y)}" stroke="{grid}"/>')
    o.append(f'<text x="{L - 8}" y="{Y(y) + 4}" text-anchor="end" fill="{ink2}">{y // 1000}k</text>')
for m in range(0, int(xmax) + 1, 10):
    o.append(f'<text x="{X(m)}" y="{H - Bm + 18}" text-anchor="middle" fill="{ink2}">{m}</text>')
o.append(f'<text x="{(L + W - R) / 2}" y="{H - 10}" text-anchor="middle" fill="{ink2}">minutes into the run</text>')
o.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(REF)}" y2="{Y(REF)}" stroke="{ink2}" stroke-width="1.5" stroke-dasharray="5 4"/>')
o.append(f'<text x="{W - R + 8}" y="{Y(REF) + 4}" fill="{ink2}">InferenceX Muse, c38</text>')
lines = (("Muse, 4 GPUs", muse, "#257de0"), ("Ergo, 8 GPUs", ergo, "#f47230"))
ly = sorted([Y(s[-1]) + 4, k] for k, (_, s, _) in enumerate(lines))
for a, b in zip(ly, ly[1:]):  # keep end labels at least 16px apart
    if b[0] - a[0] < 16:
        mid = (a[0] + b[0]) / 2; a[0], b[0] = mid - 8, mid + 8
ly = {k: y for y, k in ly}
for k, (name, s, c) in enumerate(lines):
    pts = " ".join(f"{X((i + 0.5) * B / 60):.1f},{Y(v):.1f}" for i, v in enumerate(s))
    o.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="2" stroke-linejoin="round"/>')
    i = len(s) - 1
    o.append(f'<circle cx="{X((i + 0.5) * B / 60):.1f}" cy="{Y(s[i]):.1f}" r="4" fill="{c}" stroke="#fff" stroke-width="2"/>')
    o.append(f'<text x="{W - R + 12}" y="{ly[k]:.1f}" fill="{ink}">{name}</text>')
o.append("</svg>")
(out / "throughput.svg").write_text("\n".join(o))
print(len(muse), len(ergo), round(max(muse)), round(max(ergo)))
