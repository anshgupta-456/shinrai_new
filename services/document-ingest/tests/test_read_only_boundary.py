"""The reusable document-ingest service has data/read authority only."""
from __future__ import annotations

import ast
from pathlib import Path


PACKAGE = Path(__file__).resolve().parents[1] / "shinrai_ingest"
ALLOWED_ROUTES = {
    ("get", "/health"),
    ("post", "/chunk-markdown"),
    ("post", "/ingest"),
    ("post", "/preview"),
    ("post", "/render"),
}
FORBIDDEN_IMPORT_ROOTS = {
    "boto3",
    "caldav",
    "hermes",
    "paramiko",
    "smtplib",
}


def package_sources():
    return sorted(PACKAGE.rglob("*.py"))


def test_no_agent_executor_or_product_source_dependency():
    for source in package_sources():
        text = source.read_text(encoding="utf-8")
        assert "projects/shinrai" not in text
        assert "approval_executor" not in text
        tree = ast.parse(text, filename=str(source))
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".")[0])
        assert imports.isdisjoint(FORBIDDEN_IMPORT_ROOTS), (
            f"{source} imports a forbidden agent, connector, or remote-write library"
        )


def test_service_exposes_only_declared_read_and_transform_routes():
    tree = ast.parse((PACKAGE / "server.py").read_text(encoding="utf-8"))
    routes = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                continue
            if not isinstance(decorator.func.value, ast.Name) or decorator.func.value.id != "app":
                continue
            if decorator.func.attr not in {"get", "post", "put", "patch", "delete"}:
                continue
            assert decorator.args and isinstance(decorator.args[0], ast.Constant)
            routes.add((decorator.func.attr, decorator.args[0].value))
    assert routes == ALLOWED_ROUTES
    assert not {method for method, _ in routes} & {"put", "patch", "delete"}
