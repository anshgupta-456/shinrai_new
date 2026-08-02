"""Recipe catalog loader (P4-M4)."""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from sil.dto.dag import WorkflowRecipe
from sil.errors import ConfigError, ValidationError
from sil.recipes.schema import parse_recipe

_DEFAULT = Path(__file__).resolve().parent / "catalog"


class RecipeCatalog:
    def __init__(self, recipes: dict[tuple[str, str], WorkflowRecipe], *, path: Path) -> None:
        self._recipes = recipes
        self.path = path

    @classmethod
    def load(cls, path: Path | None = None) -> RecipeCatalog:
        catalog_path = path or recipe_catalog_dir()
        if not catalog_path.is_dir():
            raise ConfigError(
                "sil.recipe.catalog_missing",
                f"recipe catalog not found: {catalog_path}",
            )
        recipes: dict[tuple[str, str], WorkflowRecipe] = {}
        for file in sorted(catalog_path.glob("*.yaml")):
            raw = yaml.safe_load(file.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValidationError(
                    "sil.recipe.invalid_record",
                    f"recipe must be a mapping: {file.name}",
                )
            recipe = parse_recipe(raw, source=file.name)
            if file.stem != recipe.recipe_id:
                raise ValidationError(
                    "sil.recipe.id_filename_mismatch",
                    f"{file.name} recipe_id must match filename stem",
                    field="recipe_id",
                )
            key = (recipe.recipe_id, recipe.version)
            if key in recipes:
                raise ValidationError(
                    "sil.recipe.duplicate",
                    f"duplicate recipe {key!r}",
                )
            recipes[key] = recipe
        if not recipes:
            raise ValidationError(
                "sil.recipe.catalog_empty",
                f"no recipes in {catalog_path}",
            )
        return cls(recipes, path=catalog_path)

    def get(self, recipe_id: str, version: str) -> WorkflowRecipe:
        try:
            return self._recipes[(recipe_id, version)]
        except KeyError as exc:
            raise ValidationError(
                "sil.recipe.unknown",
                f"unknown recipe {recipe_id!r}@{version!r}",
                field="recipe_id",
            ) from exc

    def latest(self, recipe_id: str) -> WorkflowRecipe:
        versions = [v for (rid, v) in self._recipes if rid == recipe_id]
        if not versions:
            raise ValidationError(
                "sil.recipe.unknown",
                f"unknown recipe {recipe_id!r}",
                field="recipe_id",
            )
        # Lexicographic is fine for "1", "2", …; pin explicitly in get() for prod.
        version = sorted(versions)[-1]
        return self.get(recipe_id, version)

    def recipe_ids(self) -> frozenset[str]:
        return frozenset(rid for rid, _ in self._recipes)


def recipe_catalog_dir() -> Path:
    raw = os.environ.get("SIL_RECIPE_CATALOG_PATH", "").strip()
    if raw:
        return Path(raw)
    return _DEFAULT
