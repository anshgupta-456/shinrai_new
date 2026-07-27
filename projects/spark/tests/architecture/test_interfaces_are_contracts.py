"""``interfaces`` must stay a contract, not a base-class library.

import-linter proves the module imports nothing but ``common``. It cannot prove that
the contents are still *contracts* — a Protocol with a filled-in method body is an
inherited implementation wearing a Protocol's clothes, and the first one to appear is
the point at which the seam stops being swappable.

Two properties are checked here:

* every Protocol method is unimplemented, and
* every value object is frozen, because a mutable one passed between the scheduler and
  the memory manager can be edited by whichever holds it second.
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
import pkgutil
import textwrap
from importlib import import_module
from types import ModuleType
from typing import Protocol, get_type_hints

import spark.interfaces


def _interface_modules() -> list[ModuleType]:
    return [
        import_module(f"spark.interfaces.{info.name}")
        for info in pkgutil.iter_modules(spark.interfaces.__path__)
    ]


def _declared_classes(module: ModuleType) -> list[type]:
    return [
        obj
        for name, obj in vars(module).items()
        if isinstance(obj, type) and obj.__module__ == module.__name__ and not name.startswith("_")
    ]


def _is_protocol(cls: type) -> bool:
    # typing sets this on every class whose direct bases include Protocol, and sets it
    # to False on concrete subclasses, so it distinguishes the two.
    return getattr(cls, "_is_protocol", False) is True


def _method_is_unimplemented(func: object) -> bool:
    """True when the body is only a docstring and/or `...`/`pass`."""
    source = textwrap.dedent(inspect.getsource(func))  # type: ignore[arg-type]
    tree = ast.parse(source)
    definition = tree.body[0]
    assert isinstance(definition, ast.FunctionDef | ast.AsyncFunctionDef)
    for statement in definition.body:
        match statement:
            case ast.Pass():
                continue
            case ast.Expr(value=ast.Constant(value=v)) if v is Ellipsis or isinstance(v, str):
                continue
            case _:
                return False
    return True


def test_every_protocol_method_is_unimplemented() -> None:
    implemented: list[str] = []
    for module in _interface_modules():
        for cls in _declared_classes(module):
            if not _is_protocol(cls):
                continue
            for name, member in vars(cls).items():
                if name.startswith("_"):
                    continue
                func = member.fget if isinstance(member, property) else member
                if not callable(func):
                    continue
                if not _method_is_unimplemented(func):
                    implemented.append(f"{module.__name__}.{cls.__name__}.{name}")
    assert implemented == []


def test_every_interface_value_object_is_frozen() -> None:
    mutable: list[str] = []
    for module in _interface_modules():
        for cls in _declared_classes(module):
            if not dataclasses.is_dataclass(cls):
                continue
            params = cls.__dataclass_params__  # type: ignore[attr-defined]
            if not params.frozen:
                mutable.append(f"{module.__name__}.{cls.__name__}")
    assert mutable == []


def test_the_unimplemented_check_rejects_a_real_body() -> None:
    """Guards the guard: an allow-everything checker would pass the test above."""

    class Sneaky(Protocol):
        def looks_abstract(self) -> int:
            return 7

    assert not _method_is_unimplemented(Sneaky.looks_abstract)


def test_interface_annotations_resolve() -> None:
    """Every annotation must be resolvable at runtime.

    Not pedantry: the manifest and the DTOs are pydantic models built from these
    types, and pydantic resolves annotations at class-creation time. A forward
    reference that only type-checks would fail at import in a later phase.
    """
    for module in _interface_modules():
        for cls in _declared_classes(module):
            if dataclasses.is_dataclass(cls):
                get_type_hints(cls)
