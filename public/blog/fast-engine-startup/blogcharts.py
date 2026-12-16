"""Charts for the fast engine startup post.

Usage: python3 blogcharts.py <outdir>

Writes:
  startup.svg   time to ready on one L4 for Qwen3-8B, split into phases
  s3-pull.svg   Model Streamer pull_files from S3, before and after the change

Startup phases come from the engine logs of each run:
  cold:    "Model loading took ... seconds" (weights), "init engine ... took ... s"
           (torch.compile, CUDA graphs and KV cache), and creation to Ready for the total
  restore: Snapshot's restore proxy, from "Waiting for restore" to "Restore complete"
S3 times are medians of three runs on an m6in.2xlarge in us-east-1, written to memory.
"""
import sys
from pathlib import Path

INK, INK2, GRID, BG = "#191919", "#666666", "#e6e6e6", "#ffffff"
BLUE, GREEN, ORANGE, GREY = "#257de0", "#00b894", "#f47230", "#b8b8b8"

# (label, total seconds, [(phase, seconds, color)]); the phases before the last fill
# in from the logs, and the last one is whatever remains of the total.
STARTUP = [
    ("vLLM 0.35, cold", 110, [("Load weights", 15.8, BLUE),
                              ("Compile, CUDA graphs, KV cache", 43.1, ORANGE)]),
    ("vLLM 0.35, restored", 22, [("Restore", 18.4, GREEN)]),
    ("vLLM 0.31, cold", 149, [("Load weights", 17.6, BLUE),
                              ("Compile, CUDA graphs, KV cache", 68.8, ORANGE)]),
    ("vLLM 0.31, restored", 23, [("Restore", 18.6, GREEN)]),
]
OTHER = ("Pod, container, imports and API server", GREY)

# (label, before seconds, after seconds)
S3 = [
    ("8 small files, 16 MB", 0.63, 0.35),
    ("Whole model, 16.4 GB", 40.3, 40.5),
]


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;")


def startup(out):
    w, left, right, top, bar, gap = 860, 190, 70, 60, 46, 34
    h = top + len(STARTUP) * (bar + gap) + 112
    scale = (w - left - right) / max(t for _, t, _ in STARTUP)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" font-family="Inter, system-ui, sans-serif" font-size="13">',
         f'<rect width="{w}" height="{h}" fill="{BG}"/>',
         f'<text x="{left}" y="28" fill="{INK}" font-size="15" font-weight="600">Qwen3-8B on one L4: seconds from pod creation to ready</text>']
    for s in range(0, 151, 25):
        x = left + s * scale
        o.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top - 8}" y2="{h - 92}" stroke="{GRID}"/>')
        o.append(f'<text x="{x:.1f}" y="{h - 76}" text-anchor="middle" fill="{INK2}">{s}</text>')
    legend = {}
    for i, (label, total, phases) in enumerate(STARTUP):
        y = top + i * (bar + gap)
        o.append(f'<text x="{left - 12}" y="{y + bar / 2 + 5}" text-anchor="end" fill="{INK}">{esc(label)}</text>')
        x = left
        for name, sec, color in phases + [(OTHER[0], total - sum(p[1] for p in phases), OTHER[1])]:
            o.append(f'<rect x="{x:.1f}" y="{y}" width="{sec * scale:.1f}" height="{bar}" fill="{color}"/>')
            if sec * scale > 34:
                o.append(f'<text x="{x + sec * scale / 2:.1f}" y="{y + bar / 2 + 5}" text-anchor="middle" fill="#ffffff">{sec:.0f}</text>')
            legend[name] = color
            x += sec * scale
        o.append(f'<text x="{x + 8:.1f}" y="{y + bar / 2 + 5}" fill="{INK}" font-weight="600">{total} s</text>')
    for k, (name, color) in enumerate(legend.items()):
        lx, ly = left + (k % 2) * 300, h - 40 + (k // 2) * 22
        o.append(f'<rect x="{lx}" y="{ly - 10}" width="12" height="12" fill="{color}"/>')
        o.append(f'<text x="{lx + 18}" y="{ly}" fill="{INK2}">{esc(name)}</text>')
    o.append("</svg>")
    (out / "startup.svg").write_text("\n".join(o) + "\n")


def s3pull(out):
    w, left, right, top, bar = 860, 190, 150, 60, 22
    group = 2 * bar + 30
    h = top + len(S3) * group + 50
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" font-family="Inter, system-ui, sans-serif" font-size="13">',
         f'<rect width="{w}" height="{h}" fill="{BG}"/>',
         f'<text x="{left}" y="28" fill="{INK}" font-size="15" font-weight="600">Model Streamer pull_files from S3: seconds, relative to before</text>']
    for i, (label, before, after) in enumerate(S3):
        y = top + i * group
        scale = (w - left - right) / max(before, after)  # each pair on its own scale
        o.append(f'<text x="{left - 12}" y="{y + bar + 5}" text-anchor="end" fill="{INK}">{esc(label)}</text>')
        for j, (name, sec, color) in enumerate([("before", before, GREY), ("after", after, BLUE)]):
            yy = y + j * bar
            o.append(f'<rect x="{left}" y="{yy}" width="{sec * scale:.1f}" height="{bar - 4}" fill="{color}"/>')
            o.append(f'<text x="{left + sec * scale + 8:.1f}" y="{yy + bar - 8}" fill="{INK}">{name} {sec:g} s</text>')
    o.append("</svg>")
    (out / "s3-pull.svg").write_text("\n".join(o) + "\n")


if __name__ == "__main__":
    out = Path(sys.argv[1])
    startup(out)
    s3pull(out)
