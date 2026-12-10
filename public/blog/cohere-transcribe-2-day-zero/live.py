"""Transcribe a recorded call as if it were live, then turn it into a claim.

Splits the recording at pauses, and sends each utterance to the transcription model as soon
as the recording reaches the end of it, so the transcript keeps pace with the audio. When the
call ends, the full transcript goes to a chat model for the claim record.

Usage: GATEWAY=https://... API_KEY=... python3 -I live.py call.wav --llm-model NAME [--asr-model NAME]
Needs ffmpeg on PATH (for pause detection).
"""
import argparse, io, json, os, re, subprocess, sys, textwrap, time, urllib.error, wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from call_to_claim import extract, post  # noqa: E402

DIM, BOLD, PURPLE, GREEN, RESET = "\033[2m", "\033[1m", "\033[38;5;141m", "\033[38;5;79m", "\033[0m"


def utterances(wav: Path, noise="-50dB", gap=0.2, min_len=2.5):
    """(start, end) seconds of speech between pauses."""
    log = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(wav), "-af", f"silencedetect=noise={noise}:d={gap}",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
    with wave.open(str(wav)) as w:
        total = w.getnframes() / w.getframerate()
    edges, cur = [], 0.0
    for s, e in zip(starts, ends + [total]):
        if s - cur > 0.3:
            edges.append((cur, s))
        cur = e
    if total - cur > 0.3:
        edges.append((cur, total))
    merged = []  # join short pieces so each request carries a phrase, not a word
    for s, e in edges:
        if merged and merged[-1][1] - merged[-1][0] < min_len:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    return merged


def clip(wav: Path, a: float, b: float) -> bytes:
    with wave.open(str(wav)) as w:
        r = w.getframerate()
        w.setpos(int(a * r))
        frames = w.readframes(int((b - a) * r))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as o:
            o.setparams(w.getparams())
            o.writeframes(frames)
    return buf.getvalue()


def transcribe(base, model, token, audio: bytes, log) -> str:
    import uuid
    for attempt in range(4):
        b = uuid.uuid4().hex
        body = b"".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                        for k, v in (("model", model), ("language", "en")))
        body += (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="u.wav"\r\n'
                 "Content-Type: audio/wav\r\n\r\n").encode() + audio + f"\r\n--{b}--\r\n".encode()
        try:
            return post(f"{base}/v1/audio/transcriptions", token, body, f"multipart/form-data; boundary={b}")["text"].strip()
        except urllib.error.HTTPError as e:
            log.write(f"retry {attempt + 1}: HTTP {e.code} {e.read()[:200]!r}\n")
    raise RuntimeError("transcription failed after retries")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wav", type=Path)
    ap.add_argument("--asr-model", default="ml-team/cohere-transcribe-2")
    ap.add_argument("--llm-model", required=True)
    ap.add_argument("--log", default="live.log")
    a = ap.parse_args()
    base, token = os.environ["GATEWAY"], os.environ.get("API_KEY", "")
    log = open(a.log, "a")
    segs = utterances(a.wav)
    width = 96
    print(f"{PURPLE}●{RESET} {BOLD}Live call{RESET} {DIM}· {a.asr_model} via the Modelplane gateway{RESET}\n", flush=True)
    t0, lines = time.monotonic(), []
    if os.environ.get("T0_FILE"):
        Path(os.environ["T0_FILE"]).write_text(repr(time.time()))
    for s, e in segs:
        while (now := time.monotonic() - t0) < e:
            print(f"\r  {PURPLE}●{RESET} {DIM}listening {int(now) // 60:02d}:{int(now) % 60:02d}{RESET}", end="", flush=True)
            time.sleep(0.1)
        r0 = time.monotonic()
        text = transcribe(base, a.asr_model, token, clip(a.wav, s, e), log)
        lat = time.monotonic() - r0
        lines.append(text)
        stamp = f"{int(s) // 60:02d}:{int(s) % 60:02d}"
        body = textwrap.wrap(text, width - 10) or [""]
        print(f"\r\033[K  {DIM}{stamp}{RESET}  {body[0]}" + "".join(f"\n         {x}" for x in body[1:]) + f"  {DIM}{lat:.2f}s{RESET}", flush=True)
    print(f"\n{GREEN}■{RESET} {BOLD}Call ended{RESET} {DIM}· sending the transcript to {a.llm_model}{RESET}", flush=True)
    r0 = time.monotonic()
    import threading
    done = threading.Event()
    def spin():
        frames = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
        i = 0
        while not done.wait(0.1):
            print(f"\r  {PURPLE}{frames[i % 10]}{RESET} {DIM}extracting the claim {time.monotonic() - r0:4.1f}s{RESET}", end="", flush=True)
            i += 1
        print("\r\033[K", end="", flush=True)
    th = threading.Thread(target=spin); th.start()
    try:
        claim = extract(base, a.llm_model, token, " ".join(lines))
    finally:
        done.set(); th.join()
    print(f"\n{BOLD}Claim record{RESET} {DIM}({time.monotonic() - r0:.1f}s){RESET}")
    def show(k, v):
        v = "—" if v in (None, "", []) else v
        out = textwrap.wrap(str(v), width - 24) or [""]
        print(f"  {DIM}{k:<20}{RESET}{out[0]}" + "".join(f"\n  {'':<20}{x}" for x in out[1:]))
    show("policy", claim.get("policy_number"))
    show("claimant", claim.get("claimant_name"))
    show("when", claim.get("loss_date_time"))
    show("where", claim.get("loss_address"))
    show("cause", claim.get("cause_of_loss"))
    show("injuries", "none" if claim.get("injuries") is False else claim.get("injuries"))
    items = ", ".join(p.get("item", "") for p in claim.get("personal_property") or [])
    show("contents", f"{items} (${claim.get('estimated_contents_total_usd'):,})" if claim.get("estimated_contents_total_usd") else items)
    for i, n in enumerate(claim.get("next_steps") or []):
        show("next steps" if i == 0 else "", f"• {n}")
    Path(a.wav.with_suffix(".live.json")).write_text(json.dumps({"lines": lines, "claim": claim}, indent=2))


if __name__ == "__main__":
    main()
