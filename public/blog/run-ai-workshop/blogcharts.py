"""Charts for the Run:ai workshop post.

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

# Colors for the site's dark theme (background #001D2F); the three data colors
# pass the dataviz validator against that background.
INK, INK2, GRID, AXIS, BG = "#ffffff", "#B0AFCC", "#163246", "#2C5067", "#001D2F"
BLUE, ORANGE, AQUA, GREY, LIGHT = "#338ced", "#e76624", "#00a888", "#5f7a8f", "#3a5568"
GREEN_TEXT = "#53c556"
FONT = 'font-family="Inter, system-ui, -apple-system, sans-serif"'

# (label, total seconds, [(phase, seconds, color)]); the phases before the last fill
# in from the logs, and the last one is whatever remains of the total.
STARTUP = [
    ("vLLM 0.35, cold", 110, [("Load weights", 15.8, BLUE),
                              ("Compile, CUDA graphs, KV cache", 43.1, ORANGE)]),
    ("vLLM 0.35, restored", 21, [("Restore from checkpoint", 18.4, AQUA),
                                  ("Pod and container", 2.6, LIGHT)]),
]
OTHER = ("Pod, container, imports, API server", GREY)

S3 = [  # (label, before runs, after runs), seconds
    ("8 small files, 16 MB", (0.72, 0.53, 0.54), (0.30, 0.29, 0.29)),
    ("Whole model, 48 files, 16.4 GB", (38.4, 37.5, 36.4), (34.5, 34.2, 35.1)),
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
    w, left, right = 860, 110, 70
    top, bh, pair_gap, group_gap = 146, 34, 10, 44
    gap = 2  # surface gap between stacked segments
    xmax = 125
    scale = (w - left - right) / xmax
    groups = [STARTUP]
    plot_h = len(groups) * (2 * bh + pair_gap) + (len(groups) - 1) * group_gap
    h = top + plot_h + 58
    o = svg_open(w, h)
    o.append(f'<text x="24" y="36" fill="{INK}" font-size="19" font-weight="700">Restored from a checkpoint, vLLM was ready 5.2× sooner</text>')
    o.append(f'<text x="24" y="60" fill="{INK2}" font-size="13">Qwen3-8B, vllm serve 0.35, one NVIDIA L4. Seconds from pod creation to Ready. Cold: 1 run. Restored: median of 3.</text>')
    # legend, one row
    names = {}
    for _, total, phases in STARTUP:
        for n, _, c in phases:
            names.setdefault(n, c)
    names = {"Load weights": BLUE, "Compile, CUDA graphs, KV cache": ORANGE,
             OTHER[0]: OTHER[1], "Restore from checkpoint": AQUA,
             "Pod and container": LIGHT}
    lx, ly = 24, 84
    for n, c in names.items():
        iw = 17 + len(n) * 6.6 + 22
        if lx + iw > w - 24:
            lx, ly = 24, ly + 20
        o.append(f'<rect x="{lx}" y="{ly}" width="11" height="11" rx="2" fill="{c}"/>')
        o.append(f'<text x="{lx + 17}" y="{ly + 10}" fill="{INK2}" font-size="12">{esc(n)}</text>')
        lx += iw
    # grid
    for s in range(0, xmax + 1, 25):
        x = left + s * scale
        o.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top - 6}" y2="{top + plot_h + 6}" stroke="{GRID if s else AXIS}"/>')
        o.append(f'<text x="{x:.1f}" y="{top + plot_h + 26}" text-anchor="middle" fill="{INK2}" font-size="12">{s}</text>')
    o.append(f'<text x="{left + xmax * scale:.1f}" y="{top + plot_h + 44}" text-anchor="end" fill="{INK2}" font-size="12">seconds</text>')
    y = top
    for g in groups:
        for label, total, phases in g:
            kind = label.split(", ")[1]
            o.append(f'<text x="{left - 14}" y="{y + bh / 2 + 5}" text-anchor="end" fill="{INK}" font-weight="600">{esc(kind.capitalize())}</text>')
            rest = total - sum(p[1] for p in phases)
            segs = phases + ([(OTHER[0], rest, OTHER[1])] if rest > 0.05 else [])
            x = left
            for k, (name, sec, color) in enumerate(segs):
                sw = sec * scale - (gap if k < len(segs) - 1 else 0)
                o.append(bar(x, y, sw, bh, color, r=4 if k == len(segs) - 1 else 0))
                if sw > 30 and color not in (GREY, LIGHT):
                    o.append(f'<text x="{x + sw / 2:.1f}" y="{y + bh / 2 + 4.5}" text-anchor="middle" fill="#ffffff" font-size="12" font-weight="600">{sec:.0f}</text>')
                x += sec * scale
            o.append(f'<text x="{x + 8:.1f}" y="{y + bh / 2 + 5}" fill="{INK}" font-size="14" font-weight="700">{total} s</text>')
            y += bh + pair_gap
        y += group_gap - pair_gap
    o.append("</svg>")
    (out / "startup.svg").write_text("\n".join(o) + "\n")


def median(xs):
    return sorted(xs)[len(xs) // 2]


def s3pull(out):
    # Two panels, each on its own axis: the downloads differ 1000-fold in size.
    w, pw, pgap, top, bh = 860, 388, 36, 104, 30
    h = top + 2 * bh + 12 + 50
    o = svg_open(w, h)
    o.append(f'<text x="24" y="36" fill="{INK}" font-size="19" font-weight="700">Model Streamer pull_files from S3, before and after the change</text>')
    o.append(f'<text x="24" y="60" fill="{INK2}" font-size="13">Qwen3-8B from a bucket in the same region. Bars are the median of 3 runs, whiskers the range.</text>')
    for i, (label, before, after) in enumerate(S3):
        px = 24 + i * (pw + pgap)
        left, plot = px + 62, pw - 62 - 64
        hi = max(before)
        step = 0.2 if hi < 1 else 10
        xmax = step * (int(hi / step) + 1)
        scale = plot / xmax
        o.append(f'<text x="{px}" y="{top - 16}" fill="{INK}" font-weight="600">{esc(label)}</text>')
        o.append(f'<text x="{px + pw}" y="{top - 16}" text-anchor="end" fill="{GREEN_TEXT}" font-weight="700">{median(before) / median(after):.2f}× faster</text>')
        t = 0.0
        while t <= xmax + 1e-9:
            x = left + t * scale
            o.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top - 4}" y2="{top + 2 * bh + 12}" stroke="{GRID if t else AXIS}"/>')
            o.append(f'<text x="{x:.1f}" y="{top + 2 * bh + 30}" text-anchor="middle" fill="{INK2}" font-size="12">{t:g}</text>')
            t += step
        for j, (name, runs, color) in enumerate([("Before", before, GREY), ("After", after, BLUE)]):
            yy = top + j * (bh + 8)
            m, lo, hi_ = median(runs), min(runs), max(runs)
            o.append(f'<text x="{left - 10}" y="{yy + bh / 2 + 5}" text-anchor="end" fill="{INK2}">{name}</text>')
            o.append(bar(left, yy, m * scale, bh, color, r=4))
            cy = yy + bh / 2
            o.append(f'<path d="M{left + lo * scale:.1f},{cy} H{left + hi_ * scale:.1f} M{left + lo * scale:.1f},{cy - 6} v12 M{left + hi_ * scale:.1f},{cy - 6} v12" stroke="{INK}" stroke-width="1.5" fill="none"/>')
            o.append(f'<text x="{left + max(m, hi_) * scale + 8:.1f}" y="{cy + 5}" fill="{INK}" font-size="14" font-weight="700">{m:g} s</text>')
    o.append("</svg>")
    (out / "s3-pull.svg").write_text("\n".join(o) + "\n")


if __name__ == "__main__":
    out = Path(sys.argv[1])
    startup(out)
    s3pull(out)
