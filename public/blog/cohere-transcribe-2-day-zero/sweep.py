"""Concurrency sweep for an OpenAI-compatible transcription engine, run in-cluster.

Downloads Cohere's 28 FLEURS test clips from Hugging Face, then for each concurrency level
keeps N requests in flight for DURATION seconds against BASE/v1/audio/transcriptions.
Reports audio seconds transcribed per wall second (RTFx), latency percentiles and errors
as one JSON line per level. Each request appends 1 to 200 ms of silence to its clip, so no
two requests carry the same bytes and the engine can't reuse cached work from an earlier one.
BASE is the engine's own address (no auth), and the model is the first one /v1/models lists.
"""
import concurrent.futures as cf, io, json, os, random, threading, time, urllib.request, uuid, wave

BASE = os.environ["BASE"]
LEVELS = [int(x) for x in os.environ.get("LEVELS", "1,8,32,64,128,256").split(",")]
DURATION = float(os.environ.get("DURATION", "90"))
REPO = "https://huggingface.co/CohereLabs/cohere-transcribe-2.0-vllm/resolve/main/tests"

samples = json.load(urllib.request.urlopen(f"{REPO}/samples.json"))["samples"]
clips = []
for s in samples:
    name = s["audio"].split("/")[-1]
    clips.append((urllib.request.urlopen(f"{REPO}/audio/{name}").read(), s["duration_s"], s["language"]))
model = json.load(urllib.request.urlopen(f"{BASE}/v1/models"))["data"][0]["id"]
print(json.dumps({"model": model, "clips": len(clips), "audio_s": round(sum(c[1] for c in clips), 1)}), flush=True)


def unique(data):
    with wave.open(io.BytesIO(data)) as w:
        params, frames = w.getparams(), w.readframes(w.getnframes())
        pad = random.randint(1, 200) * w.getframerate() // 1000 * w.getsampwidth() * w.getnchannels()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as o:
        o.setparams(params)
        o.writeframes(frames + b"\0" * pad)
    return buf.getvalue()


def one(clip):
    data, dur, lang = clip
    data = unique(data)
    b = uuid.uuid4().hex
    body = b"".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                    for k, v in (("model", model), ("language", lang)))
    body += (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
             "Content-Type: audio/wav\r\n\r\n").encode() + data + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(f"{BASE}/v1/audio/transcriptions", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    t = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            ok = "text" in json.load(r)
    except Exception:
        ok = False
    return ok, dur, time.monotonic() - t


for n in LEVELS:
    lock, lat, audio, errors = threading.Lock(), [], [0.0], [0]
    stop = time.monotonic() + DURATION

    def worker(seed):
        rnd = random.Random(seed)
        while time.monotonic() < stop:
            ok, dur, secs = one(rnd.choice(clips))
            with lock:
                if ok:
                    lat.append(secs); audio[0] += dur
                else:
                    errors[0] += 1

    t0 = time.monotonic()
    with cf.ThreadPoolExecutor(n) as ex:
        list(ex.map(worker, range(n)))
    wall = time.monotonic() - t0
    lat.sort()
    pct = lambda p: round(lat[min(len(lat) - 1, int(p * len(lat)))], 3) if lat else None
    print(json.dumps({"concurrency": n, "requests": len(lat), "errors": errors[0], "wall_s": round(wall, 1),
                      "audio_s": round(audio[0], 1), "rtfx": round(audio[0] / wall, 1),
                      "p50_s": pct(0.5), "p95_s": pct(0.95), "p99_s": pct(0.99)}), flush=True)
