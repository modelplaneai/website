"""Rebuild the benchmark samples: 300 items per class, random seed 0.

Writes data/tickets600.json, data/civil600.json and data/sms600.json for bench.py.
Uses the Hugging Face datasets server, so it needs no dependencies.
"""
import json, os, random, time, urllib.parse, urllib.request

API = "https://datasets-server.huggingface.co"


def get(path, **q):
    url = f"{API}/{path}?" + urllib.parse.urlencode(q)
    for i in range(8):
        try:
            return json.load(urllib.request.urlopen(url, timeout=60))
        except Exception:
            time.sleep(3 * (i + 1))
    raise SystemExit(f"failed: {url}")


def rows(dataset, split, where=None, n=1200, config="default"):
    out, off = [], 0
    while len(out) < n:
        q = {"dataset": dataset, "config": config, "split": split, "offset": off, "length": 100}
        if where:
            q["where"] = where
        page = get("filter" if where else "rows", **q)["rows"]
        if not page:
            break
        out += [r["row"] for r in page]
        off += 100
    return out


def pick(items, label, text):
    return [{"text": text(r), "label": label} for r in random.sample(items, 300)]


os.makedirs("data", exist_ok=True)
random.seed(0)  # each dataset reseeds, as in the original runs
T = "Tobi-Bueck/customer-support-tickets"
ticket = lambda r: ((r["subject"] or "") + "\n\n" + r["body"]).replace("\\n", "\n")
tickets = (pick(rows(T, "train", "\"language\"='en' AND (\"priority\"='critical' OR \"priority\"='high')"), True, ticket)
           + pick(rows(T, "train", "\"language\"='en' AND (\"priority\"='low' OR \"priority\"='very_low')"), False, ticket))
json.dump(tickets, open("data/tickets600.json", "w"))
random.seed(0)
C = "google/civil_comments"
civil = (pick(rows(C, "test", '"toxicity">=0.5'), True, lambda r: r["text"])
         + pick(rows(C, "test", '"toxicity"<0.1'), False, lambda r: r["text"]))
json.dump(civil, open("data/civil600.json", "w"))
random.seed(0)
sms = rows("ucirvine/sms_spam", "train", n=6000, config="plain_text")
spam = lambda r: r["label"] in (1, "spam")
sms600 = (pick([r for r in sms if spam(r)], True, lambda r: r["sms"].strip())
          + pick([r for r in sms if not spam(r)], False, lambda r: r["sms"].strip()))
json.dump(sms600, open("data/sms600.json", "w"))
