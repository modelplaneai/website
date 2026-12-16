"""Charts for the fast engine startup post.

Usage: python3 blogcharts.py <outdir>

Writes:
  startup.svg   time to ready on one L4 for Qwen3-8B, split into phases
  s3-pull.svg   Model Streamer pull_files from S3, before and after the change

Startup phases come from the engine logs of each run:
  cold:    "Model loading took ... seconds" (weights), "init engine ... took ... s"
           (torch.compile, CUDA graphs and KV cache), and creation to Ready for the total
  restore: Snapshot's restore proxy, from "Waiting for restore" to "Restore complete"
S3 times are medians of three runs (ranges in the post) on an m6in.2xlarge in us-east-1, written to memory.
"""
import sys
from pathlib import Path

INK, INK2, GRID, AXIS, BG = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
BLUE, ORANGE, AQUA, GREY = "#257de0", "#f47230", "#00b894", "#c9c9c9"
GREEN_TEXT = "#006c10"
FONT = 'font-family="Inter, system-ui, -apple-system, sans-serif"'

# (label, total seconds, [(phase, seconds, color)]); the phases before the last fill
# in from the logs, and the last one is whatever remains of the total.
STARTUP = [
    ("vLLM 0.35 serve, cold", 110, [("Load weights", 15.8, BLUE),
                                    ("Compile, CUDA graphs, KV cache", 43.1, ORANGE)]),
    ("vLLM 0.35 serve, restored", 21, [("Restore from checkpoint", 18.4, AQUA)]),
    ("vLLM 0.31 example, cold", 150, [("Load weights", 19.1, BLUE),
                                      ("Compile, CUDA graphs, KV cache", 70.2, ORANGE)]),
    ("vLLM 0.31 example, restored", 23, [("Restore from checkpoint", 18.6, AQUA)]),
]
OTHER = ("Pod, container, imports and API server", GREY)

# (label, before seconds, after seconds)
S3 = [
    ("8 small files, 16 MB", 0.54, 0.29),
    ("Whole model, 16.4 GB", 37.5, 34.5),
]


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;")


def bar(x, y, w, h, color, r=0):
    """A bar segment; r rounds only its right end, the data end."""
    if r <= 0 or w < 2 * r:
        return f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{h}" fill="{color}"/>'
    return (f'<path d="M{x:.1f},{y:.1f} h{w - r:.1f} a{r},{r} 0 0 1 {r},{r} v{h - 2 * r} '
            f'a{r},{r} 0 0 1 -{r},{r} h-{w - r:.1f} z" fill="{color}"/>')


def svg_open(w, h):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" {FONT} font-size="13">',
            f'<rect width="{w}" height="{h}" fill="{BG}"/>']


def startup(out):
    w, left, right = 860, 150, 130
    top, bh, pair_gap, group_gap = 128, 34, 10, 44
    gap = 2  # surface gap between stacked segments
    xmax = 150
    scale = (w - left - right) / xmax
    groups = [STARTUP[0:2], STARTUP[2:4]]
    plot_h = len(groups) * (2 * bh + pair_gap) + (len(groups) - 1) * group_gap
    h = top + plot_h + 58
    o = svg_open(w, h)
    o.append(f'<text x="24" y="36" fill="{INK}" font-size="19" font-weight="700">Restored from a checkpoint, vLLM was ready 5.2× sooner</text>')
    o.append(f'<text x="24" y="60" fill="{INK2}" font-size="13">Qwen3-8B on one NVIDIA L4, seconds from pod creation to Ready. Cold: one run. Restored: median of three.</text>')
    # legend, one row
    names = {}
    for _, total, phases in STARTUP:
        for n, _, c in phases:
            names.setdefault(n, c)
    names = {"Load weights": BLUE, "Compile, CUDA graphs, KV cache": ORANGE,
             OTHER[0]: OTHER[1], "Restore from checkpoint": AQUA}
    lx = 24
    for n, c in names.items():
        o.append(f'<rect x="{lx}" y="84" width="11" height="11" rx="2" fill="{c}"/>')
        o.append(f'<text x="{lx + 17}" y="94" fill="{INK2}" font-size="12">{esc(n)}</text>')
        lx += 17 + len(n) * 6.6 + 22
    # grid
    for s in range(0, xmax + 1, 25):
        x = left + s * scale
        o.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top - 6}" y2="{top + plot_h + 6}" stroke="{GRID if s else AXIS}"/>')
        o.append(f'<text x="{x:.1f}" y="{top + plot_h + 26}" text-anchor="middle" fill="{INK2}" font-size="12">{s}</text>')
    o.append(f'<text x="{left + xmax * scale:.1f}" y="{top + plot_h + 44}" text-anchor="end" fill="{INK2}" font-size="12">seconds</text>')
    o.append(f'<text x="{w - 18}" y="{top - 12}" text-anchor="end" fill="{INK2}" font-size="11.5">cold ÷ restored</text>')
    y = top
    for g in groups:
        ys = []
        for label, total, phases in g:
            kind = label.split(", ")[1]
            ver = label.split(", ")[0]
            o.append(f'<text x="{left - 14}" y="{y + bh / 2 - 2}" text-anchor="end" fill="{INK}" font-weight="600">{esc(kind.capitalize())}</text>')
            o.append(f'<text x="{left - 14}" y="{y + bh / 2 + 13}" text-anchor="end" fill="{INK2}" font-size="11.5">{esc(ver)}</text>')
            segs = phases + [(OTHER[0], total - sum(p[1] for p in phases), OTHER[1])]
            x = left
            for k, (name, sec, color) in enumerate(segs):
                sw = sec * scale - (gap if k < len(segs) - 1 else 0)
                o.append(bar(x, y, sw, bh, color, r=4 if k == len(segs) - 1 else 0))
                if sw > 30 and color != GREY:
                    o.append(f'<text x="{x + sw / 2:.1f}" y="{y + bh / 2 + 4.5}" text-anchor="middle" fill="#ffffff" font-size="12" font-weight="600">{sec:.0f}</text>')
                x += sec * scale
            o.append(f'<text x="{x + 8:.1f}" y="{y + bh / 2 + 5}" fill="{INK}" font-size="14" font-weight="700">{total} s</text>')
            ys.append((y, x))
            y += bh + pair_gap
        # speedup bracket to the right of the pair
        (y0, x0), (y1, x1) = ys
        cold, rest = g[0][1], g[1][1]
        bx = w - 58
        o.append(f'<path d="M{bx - 6},{y0 + bh / 2} h6 V{y1 + bh / 2} h-6" fill="none" stroke="{AXIS}" stroke-width="1.5"/>')
        o.append(f'<text x="{bx + 6}" y="{(y0 + y1) / 2 + bh / 2 + 6}" fill="{GREEN_TEXT}" font-size="16" font-weight="700">{cold / rest:.1f}×</text>')
        y += group_gap - pair_gap
    o.append("</svg>")
    (out / "startup.svg").write_text("\n".join(o) + "\n")


def s3pull(out):
    # Two panels, each on its own axis: the two downloads differ 100-fold in size.
    w, pw, pgap, top, bh = 860, 388, 36, 104, 30
    h = top + 2 * bh + 12 + 62
    o = svg_open(w, h)
    o.append(f'<text x="24" y="36" fill="{INK}" font-size="19" font-weight="700">Model Streamer pull_files from S3, before and after the change</text>')
    o.append(f'<text x="24" y="60" fill="{INK2}" font-size="13">Qwen3-8B from a real bucket. Median of three runs; speedup = before ÷ after. Each panel has its own scale.</text>')
    for i, (label, before, after) in enumerate(S3):
        px = 24 + i * (pw + pgap)
        left, plot = px + 62, pw - 62 - 64
        step = 0.1 if before < 1 else 10
        xmax = step * (int(before / step) + 1)
        scale = plot / xmax
        faster = f"{before / after:.2f}× faster"
        o.append(f'<text x="{px}" y="{top - 16}" fill="{INK}" font-weight="600">{esc(label)}</text>')
        o.append(f'<text x="{px + pw}" y="{top - 16}" text-anchor="end" fill="{GREEN_TEXT}" font-weight="700">{faster}</text>')
        t = 0.0
        while t <= xmax + 1e-9:
            x = left + t * scale
            o.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top - 4}" y2="{top + 2 * bh + 16}" stroke="{GRID if t else AXIS}"/>')
            o.append(f'<text x="{x:.1f}" y="{top + 2 * bh + 34}" text-anchor="middle" fill="{INK2}" font-size="12">{t:g}</text>')
            t += step * (2 if before < 1 else 1)
        for j, (name, sec, color) in enumerate([("Before", before, GREY), ("After", after, BLUE)]):
            yy = top + j * (bh + 8)
            o.append(f'<text x="{left - 10}" y="{yy + bh / 2 + 5}" text-anchor="end" fill="{INK2}">{name}</text>')
            o.append(bar(left, yy, sec * scale, bh, color, r=4))
            o.append(f'<text x="{left + sec * scale + 8:.1f}" y="{yy + bh / 2 + 5}" fill="{INK}" font-size="14" font-weight="700">{sec:g} s</text>')
    o.append("</svg>")
    (out / "s3-pull.svg").write_text("\n".join(o) + "\n")


if __name__ == "__main__":
    out = Path(sys.argv[1])
    startup(out)
    s3pull(out)
