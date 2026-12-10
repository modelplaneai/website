"""Phone call -> Cohere Transcribe 2 -> open LLM -> structured first-notice-of-loss claim.

Usage: python3 -I call_to_claim.py fnol-call.wav [--asr-base URL] [--asr-model NAME]
                                                  [--llm-base URL] [--llm-model NAME]
Both endpoints are OpenAI-compatible. Set GATEWAY and API_KEY; both models default to it.
"""
import argparse, json, os, time, urllib.request, uuid
from pathlib import Path

GATEWAY = os.environ.get("GATEWAY", "http://localhost:8000")
CLAIM_FIELDS = {
    "policy_number": "string", "claimant_name": "string", "loss_date_time": "string",
    "loss_address": "string", "cause_of_loss": "string", "damage_summary": "string",
    "injuries": "boolean", "mitigation_taken": "string",
    "personal_property": "list of {item, estimated_value_usd}", "estimated_contents_total_usd": "number",
    "next_steps": "list of string", "follow_up_flags": "list of string (missing info, fraud signals, urgency)",
}


def post(url: str, token: str, body: bytes, ctype: str) -> dict:
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": ctype})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)


def transcribe(base: str, model: str, token: str, wav: Path) -> dict:
    b = uuid.uuid4().hex
    body = b"".join(
        f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        for k, v in (("model", model), ("language", "en"))
    ) + (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{wav.name}"\r\n'
         f"Content-Type: audio/wav\r\n\r\n").encode() + wav.read_bytes() + f"\r\n--{b}--\r\n".encode()
    return post(f"{base}/v1/audio/transcriptions", token, body, f"multipart/form-data; boundary={b}")


def extract(base: str, model: str, token: str, transcript: str) -> dict:
    prompt = (
        "You are a property-insurance claims intake assistant. From this call transcript, produce the "
        "first-notice-of-loss record as a single JSON object with exactly these fields:\n"
        f"{json.dumps(CLAIM_FIELDS, indent=1)}\nUse null for anything not stated. Output JSON only.\n\n"
        f"Transcript:\n{transcript}"
    )
    body = json.dumps({"model": model, "temperature": 0, "max_tokens": 2048,
                       "response_format": {"type": "json_object"},
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    out = post(f"{base}/v1/chat/completions", token, body, "application/json")
    text = out["choices"][0]["message"]["content"].strip()
    text = text[text.find("{"): text.rfind("}") + 1]
    return json.loads(text)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("wav", type=Path)
    ap.add_argument("--asr-base", default=GATEWAY)
    ap.add_argument("--asr-model", default="ml-team/cohere-transcribe-2")
    ap.add_argument("--llm-base", default=GATEWAY)
    ap.add_argument("--llm-model", required=True, help="any chat model on the gateway")
    a = ap.parse_args()
    token = os.environ.get("API_KEY", "")

    t0 = time.monotonic()
    transcript = transcribe(a.asr_base, a.asr_model, token, a.wav)["text"]
    t1 = time.monotonic()
    claim = extract(a.llm_base, a.llm_model, token, transcript)
    t2 = time.monotonic()

    print("=== transcript ===\n" + transcript + "\n\n=== claim ===\n" + json.dumps(claim, indent=2))
    print(f"\nasr {t1 - t0:.2f}s  llm {t2 - t1:.2f}s  total {t2 - t0:.2f}s")
    out = a.wav.with_suffix(".claim.json")
    out.write_text(json.dumps({"transcript": transcript, "claim": claim,
                               "timing_s": {"asr": t1 - t0, "llm": t2 - t1}}, indent=2))
    print("wrote", out)


if __name__ == "__main__":
    main()
