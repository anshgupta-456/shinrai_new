#!/usr/bin/env python3
import json
import threading
import time
import urllib.request

SPARK = "http://127.0.0.1:8900"
TOK = "<redacted: rotate and supply via environment>"


def status():
    req = urllib.request.Request(
        SPARK + "/v1/status", headers={"Authorization": "Bearer " + TOK}
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def gen_hold(i):
    prompt = ("Y%d " % (i % 97)) * 6000
    body = json.dumps(
        {
            "model": "genius",
            "prompt": prompt[:24000],
            "max_tokens": 4096,
            "stream": True,
            "workload_class": "interactive",
        }
    ).encode()
    req = urllib.request.Request(
        SPARK + "/v1/generate",
        data=body,
        headers={"Authorization": "Bearer " + TOK, "Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.time()
    code = 0
    err = None
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            deadline = t0 + 15
            while time.time() < deadline:
                chunk = r.read(64)
                if not chunk:
                    break
                time.sleep(0.02)
            code = 200
    except Exception as e:
        code = getattr(e, "code", 0)
        try:
            err = e.read().decode()[:200]
        except Exception:
            err = str(e)[:200]
    return {"i": i, "code": code, "err": err, "s": round(time.time() - t0, 2)}


N = 20
res = []
ths = []
for i in range(N):
    t = threading.Thread(target=lambda i=i: res.append(gen_hold(i)))
    ths.append(t)
    t.start()
samples = []
t0 = time.time()
while time.time() - t0 < 14:
    s = status()
    samples.append(
        {
            "t": round(time.time() - t0, 2),
            "kv": s["resources"]["kv_reserved_bytes"]["value"],
            "out": s["budget"]["outstanding_bytes"],
            "leases": s["budget"]["leases"],
            "q": s["queues"]["total_depth"],
            "depths": s["queues"]["depths"],
        }
    )
    time.sleep(1)
for t in ths:
    t.join(timeout=60)
print("peak_kv_gb", max(x["kv"] for x in samples) / 1e9)
print("peak_leases", max(x["leases"] for x in samples))
print("peak_q", max(x["q"] for x in samples))
print("samples", json.dumps(samples, indent=2))
print("codes", sorted({r["code"] for r in res}), "n", len(res))
print("errors", [r for r in res if r["code"] != 200][:5])
