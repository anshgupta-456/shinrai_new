"""Probe the live Qwen look with a real NAM page. Not a product gate."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from drawing_pipeline.semantic.openai_compat import ask
from drawing_pipeline.semantic.plugins import PLUGINS
from drawing_pipeline.semantic.skills import bundle, load

PAGE = r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory\drawing_pipeline\jobs\18c40db74fd949baa2569fdbdc5e9e67\page_01.png"
URL = "http://192.168.30.206:8009/v1"


def dump_post(endpoint, body, spec):
    del spec
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    size = len(req.data or b"")
    print("endpoint", endpoint)
    print("bytes", size)
    print("model", body.get("model"))
    print("content kinds", [part.get("type") for part in body["messages"][0]["content"]])
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
            content = (((raw.get("choices") or ({},))[0].get("message") or {}).get("content"))
            print("STATUS", resp.status)
            print("content", str(content)[:800])
            return json.loads(content) if isinstance(content, str) else content
    except urllib.error.HTTPError as exc:
        print("STATUS", exc.code)
        print(exc.read().decode("utf-8", "replace")[:2000])
        raise


def main():
    os.environ["FACTORY_INTERPRET_URL"] = URL
    log = []
    features = ask(
        url=URL,
        page={"page_id": "page_001", "image_path": PAGE},
        package_page={
            "page_id": "page_001",
            "ocr": ({"id": "ocr_w", "text": "306", "original_text": "306"},),
            "holes": (),
            "geometry": {"outlines": ({"id": "outline_1"},)},
            "scale": {},
            "spatial": (),
            "links": (),
            "page_notes": (),
        },
        skills={name: load(name) for name in bundle()},
        spec=PLUGINS["qwen"],
        errors=log,
        post=dump_post,
    )
    print("features", features[:8])
    print("errors", log)


if __name__ == "__main__":
    main()
