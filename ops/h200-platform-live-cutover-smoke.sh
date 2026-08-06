#!/usr/bin/env bash
# Platform live cutover smoke on H200 — health + embed + rerank + genius generate.
# No Node required. Writes /tmp/platform-live-cutover.json
set -euo pipefail
GATEWAY="${SHINRAI_SPARK_URL:-http://127.0.0.1:8900}"
OUT="${PLATFORM_LIVE_EVIDENCE:-/tmp/platform-live-cutover.json}"
export GATEWAY OUT

python3 <<'PY'
import json, os, time, urllib.request

gw = os.environ["GATEWAY"].rstrip("/")
out = {"gateway": gw, "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "checks": []}

def check(name, ok, detail=""):
    out["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
    print(("PASS" if ok else "FAIL"), name, detail)

def auth_headers():
    """Bearer from SHINRAI_SPARK_TOKEN or ~/.shinrai/spark-dev-tokens.txt (token:tenant)."""
    tok = (os.environ.get("SHINRAI_SPARK_TOKEN") or "").strip()
    if not tok:
        path = os.path.expanduser("~/.shinrai/spark-dev-tokens.txt")
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    tok = line.split(":", 1)[0].strip()
                    if tok:
                        break
        except OSError:
            pass
    return {"Authorization": f"Bearer {tok}"} if tok else {}

def http(method, path, body=None, timeout=180, headers=None):
    data = None if body is None else json.dumps(body).encode()
    h = {"Content-Type": "application/json", "Accept": "application/json"}
    h.update(auth_headers())
    if headers:
        h.update(headers)
    req = urllib.request.Request(gw + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, raw
    except urllib.error.HTTPError as e:
        return e.code, e.read()

# health
st, raw = http("GET", "/health/ready", timeout=10)
ready = json.loads(raw.decode() or "{}")
check("health_ready", st == 200 and ready.get("status") == "ok", f"status={ready.get('status')}")

# embed
st, raw = http("POST", "/v1/embed", {"model": "embed", "input": "platform cutover", "workload_class": "interactive"})
emb = json.loads(raw.decode() or "{}")
ok_emb = st == 200 and isinstance(emb.get("embeddings"), list) and len(emb["embeddings"]) > 0
check("live_embed", ok_emb, f"http={st} dims={emb.get('dimensions')} n={len(emb.get('embeddings') or [])}")

# rerank
st, raw = http("POST", "/v1/rerank", {
    "model": "rerank",
    "query": "revenue",
    "passages": ["quarterly revenue grew", "weather sunny"],
    "workload_class": "interactive",
})
rr = json.loads(raw.decode() or "{}")
ok_rr = st == 200 and isinstance(rr.get("results"), list) and len(rr["results"]) >= 1
check("live_rerank", ok_rr, f"http={st} results={len(rr.get('results') or [])}")

# generate SSE (genius)
req = urllib.request.Request(
    gw + "/v1/generate",
    data=json.dumps({
        "model": "genius",
        "prompt": "Reply with exactly: OK",
        "max_tokens": 8,
        "stream": True,
        "workload_class": "interactive",
    }).encode(),
    headers={**auth_headers(), "Content-Type": "application/json", "Accept": "text/event-stream"},
    method="POST",
)
text = ""
try:
    with urllib.request.urlopen(req, timeout=180) as r:
        for line in r:
            line = line.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if not payload or payload == "[DONE]":
                continue
            chunk = json.loads(payload)
            text += chunk.get("text") or ""
    check("live_generate_genius", "OK" in text, f"text={text[:80]!r}")
except Exception as e:
    check("live_generate_genius", False, str(e)[:200])

# GBrain spark embed backend (use brain .venv — system python lacks httpx)
try:
    import runpy
    import subprocess
    brain = os.path.expanduser("~/ansh/shinrai/shinrai_new/projects/shinrai/brain")
    py = os.path.join(brain, ".venv", "bin", "python")
    if not os.path.isfile(py):
        raise RuntimeError("brain .venv missing")
    env = os.environ.copy()
    env["SHINRAI_EMBED_URL"] = gw
    env["SHINRAI_EMBED_BACKEND"] = "spark"
    env["SHINRAI_SPARK_EMBED_MODEL"] = "embed"
    if auth_headers().get("Authorization"):
        env["SHINRAI_SPARK_TOKEN"] = auth_headers()["Authorization"].split(" ", 1)[1]
    code = (
        "from shinrai_gbrain.backends import EmbedClient\n"
        "c=EmbedClient()\n"
        "v=c.embed(['cutover probe'])\n"
        "print(int(v.shape[0]), int(v.shape[1]))\n"
    )
    p = subprocess.run([py, "-c", code], cwd=brain, env=env, capture_output=True, text=True, timeout=180)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or "gbrain fail")[:240])
    parts = (p.stdout or "").strip().split()
    check(
        "gbrain_spark_embed",
        len(parts) >= 2 and parts[0] == "1" and int(parts[1]) >= 8,
        f"shape={'x'.join(parts[:2])}",
    )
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
