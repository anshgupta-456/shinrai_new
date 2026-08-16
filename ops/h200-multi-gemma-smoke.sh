#!/usr/bin/env bash
# Smoke: health + embed + rerank + generate on genius/e4b/warm12 + GBrain spark embed.
set -euo pipefail
GATEWAY="${SHINRAI_SPARK_URL:-${SHINRAI_SPARK_BASE_URL:-http://127.0.0.1:8900}}"
OUT="${MULTI_GEMMA_EVIDENCE:-/tmp/multi-gemma-smoke.json}"
export GATEWAY OUT

python3 <<'PY'
import json, os, time, urllib.request, urllib.error, subprocess

gw = os.environ["GATEWAY"].rstrip("/")
out = {
    "gateway": gw,
    "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "checks": [],
}

def check(name, ok, detail=""):
    out["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
    print(("PASS" if ok else "FAIL"), name, detail)

def http(method, path, body=None, timeout=300):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        gw + path,
        data=data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

def generate(model: str) -> str:
    req = urllib.request.Request(
        gw + "/v1/generate",
        data=json.dumps({
            "model": model,
            "prompt": "Reply with exactly: OK",
            "max_tokens": 8,
            "stream": True,
            "workload_class": "interactive",
        }).encode(),
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
        method="POST",
    )
    text = ""
    with urllib.request.urlopen(req, timeout=300) as r:
        for line in r:
            line = line.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if not payload or payload == "[DONE]":
                continue
            chunk = json.loads(payload)
            text += chunk.get("text") or ""
    return text

st, raw = http("GET", "/health/ready", timeout=10)
ready = json.loads(raw.decode() or "{}")
check("health_ready", st == 200 and ready.get("status") == "ok", f"status={ready.get('status')}")

st, raw = http("POST", "/v1/embed", {"model": "embed", "input": "multi gemma", "workload_class": "interactive"})
emb = json.loads(raw.decode() or "{}")
check(
    "live_embed",
    st == 200 and isinstance(emb.get("embeddings"), list) and emb["embeddings"],
    f"http={st} dims={emb.get('dimensions')}",
)

st, raw = http("POST", "/v1/rerank", {
    "model": "rerank",
    "query": "revenue",
    "passages": ["quarterly revenue grew", "weather sunny"],
    "workload_class": "interactive",
})
rr = json.loads(raw.decode() or "{}")
check("live_rerank", st == 200 and isinstance(rr.get("results"), list) and rr["results"], f"http={st}")

for alias in ("genius", "e4b", "warm12"):
    try:
        text = generate(alias)
        check(f"live_generate_{alias}", "OK" in text, f"text={text[:80]!r}")
    except Exception as e:
        check(f"live_generate_{alias}", False, str(e)[:240])

try:
    brain = os.path.expanduser("~/ansh/shinrai/shinrai_new/projects/shinrai/brain")
    py = os.path.join(brain, ".venv", "bin", "python")
    env = os.environ.copy()
    env["SHINRAI_EMBED_URL"] = gw
    env["SHINRAI_EMBED_BACKEND"] = "spark"
    env["SHINRAI_SPARK_EMBED_MODEL"] = "embed"
    code = (
        "from shinrai_gbrain.backends import EmbedClient\n"
        "v=EmbedClient().embed(['multi gemma'])\n"
        "print(int(v.shape[0]), int(v.shape[1]))\n"
    )
    p = subprocess.run([py, "-c", code], cwd=brain, env=env, capture_output=True, text=True, timeout=180)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or "fail")[:240])
    parts = (p.stdout or "").strip().split()
    check("gbrain_spark_embed", len(parts) >= 2 and parts[0] == "1" and int(parts[1]) >= 8, f"shape={'x'.join(parts[:2])}")
except Exception as e:
    check("gbrain_spark_embed", False, str(e)[:240])

out["ok"] = all(c["ok"] for c in out["checks"])
path = os.environ["OUT"]
with open(path, "w", encoding="utf-8") as f:
    json.dump(out, f, indent=2)
    f.write("\n")
print(f"OK={out['ok']} wrote {path}")
raise SystemExit(0 if out["ok"] else 1)
PY
