"""One-shot probe of the live Qwen interpret endpoint. Not a product gate."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from drawing_pipeline.semantic.schema import schema

URL = "http://192.168.30.206:8009/v1/chat/completions"
TEXT = '{"page":{"page_id":"p1","ocr":[{"id":"ocr_w","text":"306"}]},"skills":{}}'


def post(body):
    req = urllib.request.Request(
        URL,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = resp.read().decode("utf-8", "replace")
            print("STATUS", resp.status)
            print(raw[:1200])
    except urllib.error.HTTPError as exc:
        print("STATUS", exc.code)
        print(exc.read().decode("utf-8", "replace")[:2000])


def main():
    schema_body = {
        "model": "qwen35-9b-vision",
        "temperature": 0,
        "seed": 0,
        "max_tokens": 128,
        "response_format": {"type": "json_schema", "json_schema": {"name": "interpret", "schema": schema()}},
        "messages": [{"role": "user", "content": [{"type": "text", "text": TEXT}]}],
    }
    print("=== json_schema ===")
    post(schema_body)
    object_body = dict(schema_body)
    object_body["response_format"] = {"type": "json_object"}
    print("=== json_object ===")
    post(object_body)


if __name__ == "__main__":
    main()
