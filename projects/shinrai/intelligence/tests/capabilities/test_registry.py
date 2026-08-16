"""Capability registry load / degrade graph tests."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from sil.capabilities.registry import CapabilityRegistry, validate_degrade_graph
from sil.dto.capability import Capability, PlanConstraints
from sil.errors import ValidationError


def test_load_default_catalog() -> None:
    reg = CapabilityRegistry.load()
    assert "spark.generate" in reg.all_ids()
    assert "rag.hybrid_retrieve" in reg.all_ids()
    assert "product.ocr" in reg.all_ids()
    assert "spark.ocr" in reg.all_ids()
    caps = reg.resolve(["rag.hybrid_retrieve"])
    assert caps[0].requires == ("spark.embed", "spark.rerank", "gbrain.search")


def test_unknown_capability_fails() -> None:
    reg = CapabilityRegistry.load()
    with pytest.raises(ValidationError) as exc:
        reg.resolve(["not.a.real.capability"])
    assert exc.value.code == "sil.capability.unknown_id"


def test_degrade_graph_detects_missing(tmp_path: Path) -> None:
    bad = {
        "broken": Capability(
            capability_id="broken",
            requires=(),
            provides=(),
            constraints=PlanConstraints(),
            degrade_to=("missing.target",),
            products=("corporate",),
        )
    }
    with pytest.raises(ValidationError) as exc:
        validate_degrade_graph(bad)
    assert exc.value.code == "sil.capability.degrade_missing"


def test_degrade_cycle(tmp_path: Path) -> None:
    del tmp_path
    a = Capability(
        capability_id="a",
        requires=(),
        provides=(),
        constraints=PlanConstraints(),
        degrade_to=("b",),
        products=("corporate",),
    )
    b = Capability(
        capability_id="b",
        requires=(),
        provides=(),
        constraints=PlanConstraints(),
        degrade_to=("a",),
        products=("corporate",),
    )
    with pytest.raises(ValidationError) as exc:
        validate_degrade_graph({"a": a, "b": b})
    assert exc.value.code == "sil.capability.degrade_cycle"


def test_digest_key_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cat = tmp_path / "catalog"
    cat.mkdir()
    (cat / "spark.generate.yaml").write_text(
        yaml.dump(
            {
                "capability_id": "spark.generate",
                "requires": [],
                "provides": ["tokens"],
                "constraints": {"model_digest": "abc"},
                "degrade_to": [],
                "products": ["corporate", "education", "factory"],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("SIL_CAPABILITY_CATALOG_PATH", str(cat))
    with pytest.raises(ValidationError) as exc:
        CapabilityRegistry.load()
    assert exc.value.code == "sil.intent.digest_forbidden"
