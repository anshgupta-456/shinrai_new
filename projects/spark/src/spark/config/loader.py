"""Layered configuration loading, with the precedence written down and tested.

Order, lowest to highest: ``base.toml`` → ``{environment}.toml`` → ``SPARK_*``
environment variables → explicit overrides (the CLI layer).

Two details are deliberate and worth not undoing.

**Files are deep-merged, not replaced.** ``production.toml`` overriding a single key of
``[server]`` must leave the rest of the table intact. The stock TOML source in
pydantic-settings merges files with a shallow ``dict.update``, which silently erases
the sibling keys — the sort of defect that is invisible until the one setting you
did not restate turns out to have mattered.

**The environment must be stated.** There is no default profile. An unset
``SPARK_ENV`` quietly meaning "development" inside a production container is precisely
how the privacy assertions end up not running on the machine that needed them.
"""

from __future__ import annotations

import json
import os
import tomllib
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, override

from pydantic import BaseModel, ValidationError
from pydantic.fields import FieldInfo
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource

from spark.common.errors import ConfigurationError
from spark.config.profiles import Environment, assert_profile_invariants
from spark.config.settings import Settings

ENV_PREFIX = "SPARK_"
ENVIRONMENT_ENV_VARS = ("SPARK_ENV", "SPARK_ENVIRONMENT")
CONFIG_DIR_ENV_VAR = "SPARK_CONFIG_DIR"
BASE_FILE = "base.toml"
DEFAULT_CONFIG_DIR = Path("/etc/spark")

RESERVED_ENV_VARS = frozenset(
    {
        *ENVIRONMENT_ENV_VARS,
        CONFIG_DIR_ENV_VAR,
        # Consumed by compose for volume interpolation, not by this process. Listed so
        # that its presence in the environment is not reported as a typo.
        "SPARK_MODEL_ROOT",
        # Consumed by the engine child (``spark_engine``), not by API Settings.
        # A shared shell / compose env often exports both planes together; forbidding
        # these here made every REMOTE boot with stated H200 pools exit 78 before
        # the supervisor could spawn the engine that actually reads them.
        "SPARK_ENGINE_ADDRESS",
        "SPARK_ENGINE_DEVICE",
        "SPARK_ENGINE_RESERVE_BYTES",
        "SPARK_ENGINE_KV_POOL_BYTES",
    }
)


class _MappingSource(PydanticBaseSettingsSource):
    """Feeds a pre-built dict into pydantic-settings as one priority layer."""

    def __init__(self, settings_cls: type[BaseSettings], values: Mapping[str, Any]) -> None:
        super().__init__(settings_cls)
        self._values = dict(values)

    @override
    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        # Unused: this source supplies the whole mapping at once via __call__, so
        # per-field resolution never runs.
        raise NotImplementedError

    @override
    def __call__(self) -> dict[str, Any]:
        return dict(self._values)


def deep_merge(base: Mapping[str, Any], overlay: Mapping[str, Any]) -> dict[str, Any]:
    """Recursive merge. ``overlay`` wins for scalars; tables are merged key by key."""
    merged = dict(base)
    for key, value in overlay.items():
        existing = merged.get(key)
        if isinstance(existing, Mapping) and isinstance(value, Mapping):
            merged[key] = deep_merge(existing, value)
        else:
            merged[key] = value
    return merged


def resolve_environment(
    env: Mapping[str, str], override: str | Environment | None = None
) -> Environment:
    raw = override or next((env[name] for name in ENVIRONMENT_ENV_VARS if env.get(name)), None)
    if not raw:
        raise ConfigurationError(
            f"no environment selected: set one of {', '.join(ENVIRONMENT_ENV_VARS)}"
        )
    try:
        return Environment(str(raw).strip().lower())
    except ValueError as exc:
        known = ", ".join(e.value for e in Environment)
        raise ConfigurationError(f"unknown environment {raw!r}; expected one of {known}") from exc


def default_config_dir(env: Mapping[str, str] | None = None) -> Path:
    environ = os.environ if env is None else env
    raw = environ.get(CONFIG_DIR_ENV_VAR)
    return Path(raw) if raw else DEFAULT_CONFIG_DIR


def parse_overrides(assignments: Iterable[str]) -> dict[str, Any]:
    """Turn ``--set memory.reserve_bytes=1073741824`` into a nested dict.

    Values are parsed as JSON when possible, so numbers, booleans and lists arrive
    typed; anything else stays a string and is coerced by the model.
    """
    overrides: dict[str, Any] = {}
    for raw in assignments:
        key, separator, value = raw.partition("=")
        if not separator or not key.strip():
            raise ConfigurationError(f"malformed override {raw!r}; expected key=value")
        parts = [part for part in key.strip().split(".") if part]
        node = overrides
        for part in parts[:-1]:
            child = node.setdefault(part, {})
            if not isinstance(child, dict):
                raise ConfigurationError(f"override {key!r} conflicts with an earlier scalar")
            node = child
        node[parts[-1]] = _coerce(value)
    return overrides


def load_settings(
    *,
    config_dir: Path | None = None,
    environment: str | Environment | None = None,
    overrides: Mapping[str, Any] | None = None,
) -> Settings:
    """Resolve, validate, and assert the profile invariants. Raises on any failure.

    Environment variables are read from the process environment by design: they are
    process-global, and pretending otherwise would mean a test could pass against a
    mapping that production never consults.
    """
    resolved_env = resolve_environment(os.environ, environment)
    assert_env_vars_are_known(os.environ)
    directory = config_dir if config_dir is not None else default_config_dir()

    file_values = deep_merge(
        _read_toml(directory / BASE_FILE),
        _read_toml(directory / f"{resolved_env.value}.toml"),
    )
    # The environment is decided here, so it belongs in the top layer rather than
    # being restated in a file where it could disagree with the file that was read.
    top_values = deep_merge({"environment": resolved_env.value}, overrides or {})

    settings = _build(file_values=file_values, top_values=top_values)
    assert_profile_invariants(settings)
    return settings


def known_env_var_names(model: type[BaseModel] = Settings, prefix: str = ENV_PREFIX) -> set[str]:
    """Every ``SPARK_*`` name that maps to a real field, derived from the model tree."""
    names: set[str] = set()
    for field_name, field in model.model_fields.items():
        variable = f"{prefix}{field_name.upper()}"
        annotation = field.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            names |= known_env_var_names(annotation, f"{variable}__")
        else:
            names.add(variable)
    return names


def assert_env_vars_are_known(env: Mapping[str, str]) -> None:
    """Refuse to boot when a ``SPARK_*`` variable matches no setting.

    This check exists because ``extra="forbid"`` does not deliver it. The
    pydantic-settings environment source is field-driven: it looks up the variables it
    expects and never notices the ones it does not, so ``SPARK_MEMROY__RESERVE_BYTES``
    is silently ignored and the reserve quietly stays at its default while an operator
    believes they raised it.

    Names only are reported. A value may be a secret, and this message is logged.
    """
    unknown = sorted(
        name
        for name in env
        if name.startswith(ENV_PREFIX)
        and name not in RESERVED_ENV_VARS
        and name not in known_env_var_names()
    )
    if unknown:
        raise ConfigurationError(f"unknown configuration variables: {', '.join(unknown)}")


def _build(*, file_values: Mapping[str, Any], top_values: Mapping[str, Any]) -> Settings:
    class _Layered(Settings):
        @classmethod
        @override
        def settings_customise_sources(
            cls,
            settings_cls: type[BaseSettings],
            init_settings: PydanticBaseSettingsSource,
            env_settings: PydanticBaseSettingsSource,
            dotenv_settings: PydanticBaseSettingsSource,
            file_secret_settings: PydanticBaseSettingsSource,
        ) -> tuple[PydanticBaseSettingsSource, ...]:
            # Highest priority first. `init_settings` is unused: every layer is
            # explicit, so there is no second, invisible way for a value to arrive.
            del init_settings, dotenv_settings, file_secret_settings
            return (
                _MappingSource(settings_cls, top_values),
                env_settings,
                _MappingSource(settings_cls, file_values),
            )

    try:
        return _Layered()
    except ValidationError as exc:
        raise ConfigurationError(_describe(exc)) from exc


def _read_toml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigurationError(f"configuration file not found: {path}")
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigurationError(f"malformed TOML in {path}: {exc}") from exc


def _coerce(value: str) -> Any:
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


def _describe(exc: ValidationError) -> str:
    """Report every problem at once, and never the offending value.

    ``include_input=False`` matters: a configuration error can involve a token path or
    a secret, and a validation message is one of the least controlled log surfaces
    there is.
    """
    problems = [
        f"{'.'.join(str(part) for part in error['loc']) or '<root>'}: {error['msg']}"
        for error in exc.errors(include_url=False, include_input=False)
    ]
    return f"invalid configuration ({len(problems)} problem(s)): {'; '.join(problems)}"
