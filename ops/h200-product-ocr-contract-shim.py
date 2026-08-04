#!/usr/bin/env python3
"""Minimal product-OCR /v1/parse contract shim for H200 local-first live prove.
Not Unlimited-OCR weights — same multipart→markdown wire contract only.
"""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import re


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        return

    def do_GET(self):
        body = json.dumps(
            {
                "status": "healthy",
                "model_loaded": False,
                "backend": "product_ocr_contract_shim",
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if not self.path.startswith("/v1/parse"):
            self.send_response(404)
            self.end_headers()
            return
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n)
        text = ""
        m = re.search(br"\r\n\r\n([\s\S]*?)\r\n--", raw)
        if m:
            text = m.group(1).decode("utf-8", "replace")
        if not text.strip():
            text = "# shim\n\n(empty upload)"
        body = json.dumps(
            {
                "markdown": text,
                "regions": [],
                "backend": "product_ocr_contract_shim",
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 9010), Handler).serve_forever()
