"""Stateless container assertion.

Verifies that docker-compose.yml enforces zero persistence controls:
- read_only root filesystem
- no persistent named volumes
- security_opt no-new-privileges
- drop ALL capabilities
"""

from __future__ import annotations

from pathlib import Path
import yaml

PROJECT_ROOT = Path(__file__).parent.parent.parent


def test_compose_stateless_controls() -> None:
    compose_path = PROJECT_ROOT / "docker-compose.yml"
    assert compose_path.is_file(), "docker-compose.yml must exist"

    data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    assert "services" in data
    assert "spark" in data["services"]

    spark = data["services"]["spark"]
    assert spark.get("read_only") is True, "spark service must be read_only: true"
    assert "volumes" not in spark, "spark service must not mount persistent volumes"
    assert spark.get("security_opt") == ["no-new-privileges:true"]
    assert spark.get("cap_drop") == ["ALL"]
