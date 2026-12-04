"""Charts and CSVs for the B300 post, from AgentX profile_export.jsonl files.

Usage: python3 blogcharts.py <outdir> <muse-simulated.jsonl> <muse-natural.jsonl> <ergo.jsonl>

Writes:
  pareto.svg                 throughput per GPU against p90 interactivity: InferenceX's published B300 TP4
                             Muse points and our Muse runs at 38 sessions
  pareto-ergo.svg            the same for Ergo: vLLM's published B300 points and our run at 41 sessions
  throughput.svg / -2min.csv estimated input+output tok/s per GPU over the run, two-minute bins
  interactivity-p90.svg / -2min.csv   p90 interactivity over the run, two-minute bins
  results.csv                one row per run
Throughput spreads each successful request's input+output tokens evenly over its start..end span.
Interactivity is 1000 / inter-token latency (ms) per request; p90 is the speed 90% of requests reach.
"""
import csv, json, sys
from pathlib import Path

B = 120  # seconds per bin
# InferenceX, Muse-Spark-Open fp4 agentic-traces on b300_sglang, run 44439972821 (2026-11-21; job logs at github.com/SemiAnalysisAI/InferenceX/actions/runs/44439972821), TP4/EP4 with KV offload,
# simulated acceptance 4.05: (concurrency, p90 interactivity tok/s/user, input+output tok/s per GPU).
IX = [(16, 199.2, 25074), (28, 137.6, 39336), (32, 120.9, 42352), (38, 108.1, 47916), (48, 69.5, 56076)]
IX38 = IX[3]
# vLLM, Ergo MXFP4 on 8x B300 (TP8/EP8), AgentX, from the vLLM project's day-0 announcement on X (2026-12-03):
# (label, p90 interactivity, input+output tok/s per GPU). c64 and c1's interactivity are stated in the post;
# the middle point and c1's throughput are read from its chart.
VLLM_ERGO = [("c64", 41, 35600), ("", 91, 25300), ("c1", 137, 2000)]
INK, INK2, GRID, BG = "#191919", "#666666", "#e6e6e6", "#ffffff"
COLORS = {"muse-sim": "#257de0", "muse-nat": "#00b894", "ergo": "#f47230"}


def load(path, gpus):
    rows = []
    for l in open(path):
        try:
            rows.append(json.loads(l))
        except json.JSONDecodeError:  # a partial last line from a live copy
            pass
    prof = [r for r in rows if r["metadata"].get("benchmark_phase") == "profiling"]
    ok = [r for r in prof if not r.get("error")]
    v = lambda r, k: (r["metrics"].get(k) or {}).get("value") or 0
    t0 = min(int(r["metadata"]["request_start_ns"]) for r in prof)
    span = (max(int(r["metadata"]["request_end_ns"]) for r in ok) - t0) / 1e9
    tput, itl = {}, {}
    for r in ok:
        s = int(r["metadata"]["request_start_ns"]) / 1e9 - t0 / 1e9
        e = max(int(r["metadata"]["request_end_ns"]) / 1e9 - t0 / 1e9, s + 1e-3)
        rate = (v(r, "input_sequence_length") + v(r, "output_sequence_length")) / (e - s)
        b = int(s // B)
        while b * B < e:
            tput[b] = tput.get(b, 0) + rate * (min(e, (b + 1) * B) - max(s, b * B))
            b += 1
        if v(r, "inter_token_latency"):
            itl.setdefault(int(e // B), []).append(v(r, "inter_token_latency"))
    n = int(span // B)  # whole bins only
    q = lambda xs, f: sorted(xs)[min(len(xs) - 1, int(f * len(xs)))]
    all_itl = [x for xs in itl.values() for x in xs]
    ttft = [v(r, "time_to_first_token") for r in ok]
    return {
        "tput": [tput.get(i, 0) / B / gpus for i in range(n)],
        "p90": [1000 / q(itl[i], 0.9) if len(itl.get(i, [])) >= 10 else None for i in range(n)],
        "row": dict(requests=len(prof), errors=len(prof) - len(ok), gpus=gpus,
                    tok_s_per_gpu=round(sum(v(r, "input_sequence_length") + v(r, "output_sequence_length") for r in ok) / span / gpus),
                    out_tok_s_per_gpu=round(sum(v(r, "output_sequence_length") for r in ok) / span / gpus),
                    interactivity_p90=round(1000 / q(all_itl, 0.9), 1), interactivity_median=round(1000 / q(all_itl, 0.5), 1),
                    ttft_p50_s=round(q(ttft, 0.5) / 1000, 2), ttft_p90_s=round(q(ttft, 0.9) / 1000, 2), ttft_p99_s=round(q(ttft, 0.99) / 1000, 2)),
    }


def frame(W, H, title, xlabel):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Inter, system-ui, sans-serif" font-size="13">',
            f'<rect width="{W}" height="{H}" fill="{BG}"/>',
            f'<text x="70" y="24" fill="{INK}" font-size="15" font-weight="600">{title}</text>',
            f'<text x="{(70 + W - 190) / 2}" y="{H - 10}" text-anchor="middle" fill="{INK2}">{xlabel}</text>']


def spread(ys, gap=16):  # keep end labels at least `gap` px apart
    items = sorted([y, k] for k, y in enumerate(ys))
    for _ in range(len(items)):
        for a, b in zip(items, items[1:]):
            if b[0] - a[0] < gap:
                mid = (a[0] + b[0]) / 2; a[0], b[0] = mid - gap / 2, mid + gap / 2
    return {k: y for y, k in items}


def timeseries(runs, key, ymax, ystep, fmt, ref, ref_label, title, path):
    W, H, L, R, T, Bm = 940, 420, 70, 270, 50, 50
    n = max(len(r[key]) for _, _, r in runs)
    X = lambda m: L + m / (n * B / 60) * (W - L - R)
    Y = lambda y: T + (1 - y / ymax) * (H - T - Bm)
    o = frame(W, H, title, "minutes into the hour")
    for y in range(0, ymax + 1, ystep):
        o += [f'<line x1="{L}" x2="{W - R}" y1="{Y(y)}" y2="{Y(y)}" stroke="{GRID}"/>',
              f'<text x="{L - 8}" y="{Y(y) + 4}" text-anchor="end" fill="{INK2}">{fmt(y)}</text>']
    for m in range(0, int(n * B / 60) + 1, 10):
        o.append(f'<text x="{X(m)}" y="{H - Bm + 18}" text-anchor="middle" fill="{INK2}">{m}</text>')
    o.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(ref)}" y2="{Y(ref)}" stroke="{INK2}" stroke-width="1.5" stroke-dasharray="5 4"/>')
    last = []
    for name, color, r in runs:
        pts = [(X((i + 0.5) * B / 60), Y(v)) for i, v in enumerate(r[key]) if v is not None]
        o.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round"/>')
        o.append(f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="4" fill="{color}" stroke="{BG}" stroke-width="2"/>')
        last.append(pts[-1][1] + 4)
    ys = spread(last + [Y(ref) + 4])
    for k, (name, color, _) in enumerate(runs):
        o.append(f'<line x1="{W - R + 10}" x2="{W - R + 26}" y1="{ys[k] - 4:.1f}" y2="{ys[k] - 4:.1f}" stroke="{color}" stroke-width="3"/>')
        o.append(f'<text x="{W - R + 32}" y="{ys[k]:.1f}" fill="{INK}">{name}</text>')
    k = len(runs)
    o.append(f'<line x1="{W - R + 10}" x2="{W - R + 26}" y1="{ys[k] - 4:.1f}" y2="{ys[k] - 4:.1f}" stroke="{INK2}" stroke-width="1.5" stroke-dasharray="4 3"/>')
    o.append(f'<text x="{W - R + 32}" y="{ys[k]:.1f}" fill="{INK2}">{ref_label}</text>')
    o.append("</svg>")
    path.write_text("\n".join(o))


def pareto(points, path, ref=None, ref_label="InferenceX published, spec decode simulated (4.05)",
           title="Muse Spark Open on B300 (AgentX): throughput per GPU against p90 interactivity", xmax=220, ymax=60000, legend_y=22000):
    W, H, L, R, T, Bm = 860, 440, 80, 40, 50, 56
    ref = ref or [(f"c{c}", x, y) for c, x, y in IX]
    X = lambda x: L + x / xmax * (W - L - R)
    Y = lambda y: T + (1 - y / ymax) * (H - T - Bm)
    o = frame(W, H, title, "p90 interactivity, output tokens per second per user")
    for y in range(0, ymax + 1, 10000):
        o += [f'<line x1="{L}" x2="{W - R}" y1="{Y(y)}" y2="{Y(y)}" stroke="{GRID}"/>',
              f'<text x="{L - 8}" y="{Y(y) + 4}" text-anchor="end" fill="{INK2}">{y // 1000}k</text>']
    for x in range(0, xmax + 1, 20 if xmax <= 160 else 40):
        o.append(f'<text x="{X(x)}" y="{H - Bm + 18}" text-anchor="middle" fill="{INK2}">{x}</text>')
    o.append(f'<text x="18" y="{(T + H - Bm) / 2}" fill="{INK2}" transform="rotate(-90 18 {(T + H - Bm) / 2})" text-anchor="middle">input + output tokens per second per GPU</text>')
    ix = sorted(ref, key=lambda p: p[1])
    o.append(f'<polyline points="{" ".join(f"{X(x):.1f},{Y(y):.1f}" for _, x, y in ix)}" fill="none" stroke="{INK2}" stroke-width="1.5" stroke-dasharray="5 4"/>')
    for c, x, y in ix:
        o.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="4" fill="{BG}" stroke="{INK2}" stroke-width="2"/>')
        if c:
            o.append(f'<text x="{X(x):.1f}" y="{Y(y) - 12:.1f}" text-anchor="middle" fill="{INK2}" font-size="12">{c}</text>')
    for name, color, x, y in points:
        o.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="6" fill="{color}" stroke="{BG}" stroke-width="2"/>')
    lx, ly = X(xmax / 55), Y(legend_y)  # legend in the empty lower left
    o.append(f'<line x1="{lx}" x2="{lx + 22}" y1="{ly}" y2="{ly}" stroke="{INK2}" stroke-width="1.5" stroke-dasharray="4 3"/>')
    o.append(f'<circle cx="{lx + 11}" cy="{ly}" r="4" fill="{BG}" stroke="{INK2}" stroke-width="2"/>')
    o.append(f'<text x="{lx + 30}" y="{ly + 4}" fill="{INK}">{ref_label}</text>')
    for k, (name, color, _, _) in enumerate(points, 1):
        o.append(f'<circle cx="{lx + 11}" cy="{ly + 22 * k}" r="6" fill="{color}"/>')
        o.append(f'<text x="{lx + 30}" y="{ly + 22 * k + 4}" fill="{INK}">{name}</text>')
    o.append("</svg>")
    path.write_text("\n".join(o))


out = Path(sys.argv[1])
sim, nat, ergo = load(sys.argv[2], 4), load(sys.argv[3], 4), load(sys.argv[4], 8)
runs = [("Muse, spec decode simulated", COLORS["muse-sim"], sim), ("Muse, spec decode real", COLORS["muse-nat"], nat), ("Ergo, spec decode real", COLORS["ergo"], ergo)]
timeseries(runs, "tput", 80000, 10000, lambda y: f"{y // 1000}k", IX38[2], "InferenceX c38, whole run",
           "Estimated input + output tokens per second per GPU, two-minute bins", out / "throughput.svg")
timeseries(runs, "p90", 160, 20, str, IX38[1], "InferenceX c38, whole run",
           "p90 interactivity, two-minute bins: output tokens per second 90% of requests reach", out / "interactivity-p90.svg")
pareto([("Modelplane, spec decode simulated (4.05), c38", COLORS["muse-sim"], sim["row"]["interactivity_p90"], sim["row"]["tok_s_per_gpu"]),
        ("Modelplane, spec decode real (~3.4), c38", COLORS["muse-nat"], nat["row"]["interactivity_p90"], nat["row"]["tok_s_per_gpu"])], out / "pareto.svg")
pareto([("Modelplane, vLLM, spec decode real, c41", COLORS["ergo"], ergo["row"]["interactivity_p90"], ergo["row"]["tok_s_per_gpu"])], out / "pareto-ergo.svg",
       ref=VLLM_ERGO, ref_label="vLLM published (middle point and c1 throughput read from its chart)",
       title="Ergo on 8x B300 (AgentX): throughput per GPU against p90 interactivity", xmax=160, ymax=40000, legend_y=9000)
for key, fname in (("tput", "throughput-2min.csv"), ("p90", "interactivity-p90-2min.csv")):
    with open(out / fname, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["minute"] + [n.lower().replace(", ", "_") for n, _, _ in runs])
        for i in range(max(len(r[key]) for _, _, r in runs)):
            w.writerow([i * B // 60] + ["" if i >= len(r[key]) or r[key][i] is None else round(r[key][i], 1) for _, _, r in runs])
with open(out / "results.csv", "w", newline="") as f:
    w = csv.writer(f)
    meta = [("Muse Spark Open", "SGLang", 38, "spec decode simulated 4.05"), ("Muse Spark Open", "SGLang", 38, "spec decode real"), ("Ergo", "vLLM", 41, "spec decode real")]
    w.writerow(["model", "engine", "sessions", "speculative_decoding"] + list(sim["row"]))
    for (m, e, c, a), (_, _, r) in zip(meta, runs):
        w.writerow([m, e, c, a] + list(r["row"].values()))
for n, _, r in runs:
    print(n, r["row"])
