#!/usr/bin/env python3
import json, urllib.request
body = json.dumps({"model": "embed", "input": "hello", "workload_class": "interactive"}).encode()
req = urllib.request.Request(
    "http://127.0.0.1:8900/v1/embed",
    data=body,
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urllib.request.urlopen(req, timeout=120) as r:
    data = json.loads(r.read().decode())
print("ok", data.get("dimensions"), len(data.get("embeddings") or []))
