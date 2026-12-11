"""Check a served Cohere Transcribe 2 against Cohere's reference outputs.

Sends Cohere's 28 bundled FLEURS clips (14 languages) through
/v1/audio/transcriptions and reports, per clip and overall:
  - parity: CER of our output vs Cohere's own reference output (transformers, verbatim)
  - accuracy: WER (CER for zh/ja/ko) vs the human FLEURS reference
  - latency and real-time factor (audio seconds / wall seconds)

Put samples.json and audio/ from the model repo's tests/ folder in ./data, then:
  GATEWAY=https://... API_KEY=... python3 -I parity.py [--model NAME] [--concurrency N]
"""
import argparse, concurrent.futures as cf, hashlib, json, os, re, time, unicodedata, urllib.error, urllib.request, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
CHAR_LANGS = {"zh", "ja", "ko"}


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[^\w\s']", " ", text)
    return " ".join(text.split())


def edits(a: list, b: list) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def units(text: str, lang: str) -> list:
    t = norm(text)
    return list(t.replace(" ", "")) if lang in CHAR_LANGS else t.split()


def transcribe(base: str, token: str, model: str, path: Path, lang: str) -> tuple[str, float]:
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in (("model", model), ("language", lang)):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
        f"Content-Type: audio/wav\r\n\r\n".encode() + path.read_bytes() + b"\r\n"
    )
    body = b"".join(parts) + f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"{base}/v1/audio/transcriptions", data=body, method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{path.name}: HTTP {e.code} {e.read()[:300]!r}") from None
    return out["text"], time.monotonic() - t0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("GATEWAY", "http://localhost:8000"))
    ap.add_argument("--model", default="ml-team/cohere-transcribe-2")
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--out", default=str(HERE / "results" / f"pol-{int(time.time())}.json"))
    a = ap.parse_args()
    token = os.environ.get("API_KEY", "")
    samples = json.loads((DATA / "samples.json").read_text())["samples"]

    def one(s: dict) -> dict:
        path = DATA / "audio" / Path(s["audio"]).name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == s["audio_sha256"], path
        text, secs = transcribe(a.base, token, a.model, path, s["language"])
        lang = s["language"]
        ref, cohere = units(s["reference"], lang), units(s["outputs"]["verbatim"]["transcript"], lang)
        ours = units(text, lang)
        return {
            "id": s["sample_id"], "lang": lang, "audio_s": s["duration_s"], "latency_s": round(secs, 3),
            "err_vs_ref": edits(ref, ours), "ref_len": len(ref),
            "err_vs_cohere": edits(list(norm(s["outputs"]["verbatim"]["transcript"])), list(norm(text))),
            "cohere_len": len(norm(s["outputs"]["verbatim"]["transcript"])),
            "cohere_err_vs_ref": edits(ref, cohere), "text": text,
        }

    t0 = time.monotonic()
    with cf.ThreadPoolExecutor(a.concurrency) as ex:
        rows = list(ex.map(one, samples))
    wall = time.monotonic() - t0

    print(f"{'clip':32} {'lang':4} {'ours':>6} {'cohere':>6} {'parity':>7} {'lat s':>6}")
    for r in rows:
        print(f"{r['id']:32} {r['lang']:4} {r['err_vs_ref']/r['ref_len']:6.1%} "
              f"{r['cohere_err_vs_ref']/r['ref_len']:6.1%} {r['err_vs_cohere']/max(r['cohere_len'],1):7.2%} {r['latency_s']:6.2f}")
    tot = lambda k: sum(r[k] for r in rows)
    audio = tot("audio_s")
    summary = {
        "clips": len(rows), "audio_s": round(audio, 1), "wall_s": round(wall, 2),
        "rtfx": round(audio / wall, 1), "concurrency": a.concurrency,
        "error_rate_ours": round(tot("err_vs_ref") / tot("ref_len"), 4),
        "error_rate_cohere_reference_output": round(tot("cohere_err_vs_ref") / tot("ref_len"), 4),
        "char_divergence_from_cohere_output": round(tot("err_vs_cohere") / tot("cohere_len"), 4),
        "exact_match_with_cohere_output": sum(r["err_vs_cohere"] == 0 for r in rows),
        "p50_latency_s": sorted(r["latency_s"] for r in rows)[len(rows) // 2],
    }
    print(json.dumps(summary, indent=2))
    Path(a.out).parent.mkdir(exist_ok=True)
    Path(a.out).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
