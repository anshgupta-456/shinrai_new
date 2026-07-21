#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK_ROOT / "service"))

from shinrai_physical_vision.contracts import ContractError  # noqa: E402
from shinrai_physical_vision.runtime import EvaluationRuntime  # noqa: E402

TOOL = json.loads((PACK_ROOT / "mcp/tool.json").read_text(encoding="utf-8"))


def runtime() -> EvaluationRuntime:
    return EvaluationRuntime(
        Path(os.environ["SHINRAI_EVAL_SOURCE_ROOT"]),
        Path(os.environ["SHINRAI_PHYSICAL_VISION_MODEL_PATH"]),
        PACK_ROOT / "legal/model-provenance.json",
    )


def dispatch(message: object, active: EvaluationRuntime) -> dict[str, object]:
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or "id" not in message:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    request_id = message["id"]
    method = message.get("method")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "shinrai-physical-vision-mcp", "version": "0.1.0"}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": [TOOL]}}
    if method == "tools/call":
        params = message.get("params")
        if not isinstance(params, dict) or params.get("name") != TOOL["name"] or not isinstance(params.get("arguments"), dict):
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32602, "message": "Tool not admitted"}}
        try:
            receipt = active.evaluate(params["arguments"])
            return {"jsonrpc": "2.0", "id": request_id, "result": {"content": [{"type": "text", "text": json.dumps(receipt, ensure_ascii=False, separators=(",", ":"))}], "isError": False}}
        except (ContractError, ValueError, OSError, RuntimeError):
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32001, "message": "Evaluation rejected by Shinrai boundary"}}
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": "Method not found"}}


def main() -> int:
    active = runtime()
    for line in sys.stdin:
        try:
            message = json.loads(line)
            response = dispatch(message, active)
        except json.JSONDecodeError:
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        sys.stdout.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
