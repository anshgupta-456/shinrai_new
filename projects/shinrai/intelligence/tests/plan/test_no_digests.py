"""No digest literals in recipes / routing / compiled DAG."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from sil.errors import ValidationError
from sil.recipes import RecipeCatalog
from sil.recipes.schema import parse_recipe
from sil.routing import ModelRouter


def test_catalog_recipes_have_no_digest_keys() -> None:
    cat = RecipeCatalog.load()
    for rid in cat.recipe_ids():
        recipe = cat.latest(rid)
        blob = repr(recipe)
        assert "digest" not in blob.lower()
        for node in recipe.nodes:
            assert "digest" not in node.op
            for k, v in node.inputs.items():
                assert "digest" not in k.lower()
                if isinstance(v, str):
                    assert "digest" not in v.lower()


def test_routing_rejects_gguf_path(tmp_path: Path) -> None:
    path = tmp_path / "routing.yaml"
    path.write_text(
        yaml.dump(
            {
                "aliases": {
                    "genius": "models/foo.gguf",
                    "fast": "fast",
                }
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValidationError) as exc:
        ModelRouter.load(path)
    assert exc.value.code in {"sil.routing.gguf_forbidden", "sil.routing.unsafe_alias"}


def test_recipe_rejects_digest_field() -> None:
    with pytest.raises(ValidationError) as exc:
        parse_recipe(
            {
                "recipe_id": "chat.simple",
                "version": "1",
                "required_capabilities": ["spark.generate"],
                "default_generate_alias": "genius",
                "model_digest": "abc",
                "nodes": [
                    {
                        "node_id": "g",
                        "op": "spark.generate",
                        "deps": [],
                        "inputs": {},
                        "budget": {},
                        "degrade_alternate": None,
                        "idempotency_key_template": "{run_id}:g",
                    }
                ],
            },
            source="test",
        )
    assert exc.value.code == "sil.intent.digest_forbidden"
