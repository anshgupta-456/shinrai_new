"""Configuration layering, validation, and the profile assertions.

These tests run against the configuration that actually ships, in ``config/``, rather
than against fixtures. A precedence test that passes on a synthetic file and fails on
the real one has tested the wrong thing.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from spark.common.errors import ConfigurationError
from spark.config.loader import (
    deep_merge,
    known_env_var_names,
    load_settings,
    parse_overrides,
    resolve_environment,
)
from spark.config.profiles import Environment
from spark.config.settings import IdentityMode, LogFormat, ModelSettings
from spark.models.manager import ManagerPolicy

# --- precedence ------------------------------------------------------------


def test_the_shipped_production_profile_is_valid(config_dir: Path) -> None:
    settings = load_settings(config_dir=config_dir, environment="production")

    assert settings.environment is Environment.PRODUCTION
    assert settings.security.identity_mode is IdentityMode.MUTUAL_TLS
    assert settings.observability.log_format is LogFormat.JSON


@pytest.mark.parametrize("environment", list(Environment))
def test_every_shipped_profile_is_valid(config_dir: Path, environment: Environment) -> None:
    """A profile that only fails when someone selects it is a latent outage."""
    assert load_settings(config_dir=config_dir, environment=environment).environment is environment


def test_a_profile_overriding_one_key_keeps_its_siblings(config_dir: Path) -> None:
    """production.toml sets only [server].host; the rest of the table must survive.

    This is the shallow-update defect that the loader's deep merge exists to avoid.
    """
    settings = load_settings(config_dir=config_dir, environment="production")

    assert str(settings.server.host) == "0.0.0.0"  # noqa: S104 — see production.toml
    assert settings.server.gateway_port == 8900
    assert settings.server.metrics_port == 8902


def test_an_environment_variable_beats_a_file(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SPARK_SERVER__GATEWAY_PORT", "9999")

    settings = load_settings(config_dir=config_dir, environment="testing")

    assert settings.server.gateway_port == 9999


def test_an_explicit_override_beats_an_environment_variable(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SPARK_SERVER__GATEWAY_PORT", "9999")

    settings = load_settings(
        config_dir=config_dir,
        environment="testing",
        overrides={"server": {"gateway_port": 7777}},
    )

    assert settings.server.gateway_port == 7777


def test_an_override_of_one_key_does_not_erase_the_table(config_dir: Path) -> None:
    settings = load_settings(
        config_dir=config_dir,
        environment="testing",
        overrides={"server": {"gateway_port": 7777}},
    )

    assert settings.server.admin_port == 8901


# --- fail closed -----------------------------------------------------------


def test_an_unset_environment_is_refused(config_dir: Path) -> None:
    """No default profile: an unset SPARK_ENV must not silently mean development."""
    with pytest.raises(ConfigurationError, match="no environment selected"):
        load_settings(config_dir=config_dir)


def test_an_unknown_environment_is_refused(config_dir: Path) -> None:
    with pytest.raises(ConfigurationError, match="unknown environment"):
        load_settings(config_dir=config_dir, environment="staging")


def test_spark_env_selects_the_profile(config_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPARK_ENV", "testing")
    assert load_settings(config_dir=config_dir).environment is Environment.TESTING


def test_a_mistyped_environment_variable_is_a_boot_failure(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A typo must not leave a default in place while an operator believes otherwise.

    pydantic-settings does not give this for free — its environment source is
    field-driven, so an unrecognised SPARK_* name is simply never read.
    """
    monkeypatch.setenv("SPARK_MEMROY__RESERVE_BYTES", "1")

    with pytest.raises(ConfigurationError, match="SPARK_MEMROY__RESERVE_BYTES"):
        load_settings(config_dir=config_dir, environment="testing")


def test_the_unknown_variable_check_does_not_echo_values(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SPARK_TYPO", "CANARY-be31")

    with pytest.raises(ConfigurationError) as caught:
        load_settings(config_dir=config_dir, environment="testing")

    assert "CANARY" not in str(caught.value)


def test_reserved_variables_are_not_reported_as_typos(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Compose + engine-child vars are not API Settings fields."""
    monkeypatch.setenv("SPARK_MODEL_ROOT", "/models")
    monkeypatch.setenv("SPARK_CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("SPARK_ENGINE_ADDRESS", "unix:///tmp/spark-engine.sock")
    monkeypatch.setenv("SPARK_ENGINE_RESERVE_BYTES", "6000000000")
    monkeypatch.setenv("SPARK_ENGINE_KV_POOL_BYTES", "90000000000")

    settings = load_settings(config_dir=config_dir, environment="testing")
    assert settings.environment is Environment.TESTING


def test_every_nested_setting_is_addressable_by_environment_variable() -> None:
    """The derived name set is what the typo check trusts, so it must be complete."""
    names = known_env_var_names()

    assert "SPARK_MEMORY__RESERVE_BYTES" in names
    assert "SPARK_SCHEDULER__FAIRNESS__REFILL_PER_SECOND" in names
    assert "SPARK_SECURITY__IDENTITY_MODE" in names


def test_a_missing_configuration_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="not found"):
        load_settings(config_dir=tmp_path, environment="testing")


def test_malformed_toml_names_the_file(tmp_path: Path) -> None:
    (tmp_path / "base.toml").write_text("this is not = = toml", encoding="utf-8")

    with pytest.raises(ConfigurationError, match="malformed TOML"):
        load_settings(config_dir=tmp_path, environment="testing")


def test_a_validation_message_never_repeats_the_value(config_dir: Path) -> None:
    """Configuration values can be secrets, and validation messages get logged."""
    with pytest.raises(ConfigurationError) as caught:
        load_settings(
            config_dir=config_dir,
            environment="testing",
            overrides={"server": {"gateway_port": "port-CANARY-9f2b"}},
        )

    assert "CANARY" not in str(caught.value)
    assert "gateway_port" in str(caught.value)


def test_all_problems_are_reported_at_once(config_dir: Path) -> None:
    """One misconfiguration per restart turns a five-minute fix into an afternoon."""
    with pytest.raises(ConfigurationError) as caught:
        load_settings(
            config_dir=config_dir,
            environment="testing",
            overrides={"server": {"gateway_port": "x", "admin_port": "y"}},
        )

    message = str(caught.value)
    assert "gateway_port" in message
    assert "admin_port" in message


# --- profile invariants ----------------------------------------------------


def test_production_refuses_to_boot_with_swap_permitted(config_dir: Path) -> None:
    """B9: hibernation or swap can write another tenant's KV cache to disk."""
    with pytest.raises(ConfigurationError, match=r"production\.privacy\.swap_disabled"):
        load_settings(
            config_dir=config_dir,
            environment="production",
            overrides={"privacy": {"require_swap_disabled": False}},
        )


def test_production_refuses_fake_identity(config_dir: Path) -> None:
    with pytest.raises(ConfigurationError, match=r"production\.identity\.mtls_required"):
        load_settings(
            config_dir=config_dir,
            environment="production",
            overrides={"security": {"identity_mode": "fake"}},
        )


def test_production_refuses_unsigned_models(config_dir: Path) -> None:
    with pytest.raises(ConfigurationError, match=r"production\.models\.signatures_required"):
        load_settings(
            config_dir=config_dir,
            environment="production",
            overrides={"models": {"require_signatures": False}},
        )


def test_every_violated_invariant_is_named(config_dir: Path) -> None:
    with pytest.raises(ConfigurationError) as caught:
        load_settings(
            config_dir=config_dir,
            environment="production",
            overrides={
                "privacy": {"require_swap_disabled": False, "require_coredumps_disabled": False}
            },
        )

    message = str(caught.value)
    assert "swap_disabled" in message
    assert "coredumps_disabled" in message


def test_no_profile_may_disable_the_decision_log(config_dir: Path) -> None:
    with pytest.raises(ConfigurationError, match="decision_log"):
        load_settings(
            config_dir=config_dir,
            environment="development",
            overrides={"observability": {"decision_log_enabled": False}},
        )


def test_development_tolerates_a_laptop(config_dir: Path) -> None:
    settings = load_settings(config_dir=config_dir, environment="development")

    assert not settings.privacy.require_swap_disabled
    assert not settings.privacy.require_hibernation_masked


# --- helpers ---------------------------------------------------------------


def test_deep_merge_recurses_and_lets_the_overlay_win() -> None:
    merged = deep_merge(
        {"a": {"x": 1, "y": 2}, "b": 3},
        {"a": {"y": 20, "z": 30}, "c": 4},
    )
    assert merged == {"a": {"x": 1, "y": 20, "z": 30}, "b": 3, "c": 4}


def test_deep_merge_does_not_mutate_its_inputs() -> None:
    base = {"a": {"x": 1}}
    deep_merge(base, {"a": {"x": 2}})
    assert base == {"a": {"x": 1}}


def test_overrides_nest_on_dots_and_parse_as_json() -> None:
    assert parse_overrides(
        ["memory.reserve_bytes=1024", "observability.metrics_enabled=false", "x=hello"]
    ) == {
        "memory": {"reserve_bytes": 1024},
        "observability": {"metrics_enabled": False},
        "x": "hello",
    }


def test_a_malformed_override_is_refused() -> None:
    with pytest.raises(ConfigurationError, match="expected key=value"):
        parse_overrides(["memory.reserve_bytes"])


def test_an_override_conflicting_with_a_scalar_is_refused() -> None:
    with pytest.raises(ConfigurationError, match="conflicts"):
        parse_overrides(["a=1", "a.b=2"])


def test_resolve_environment_is_case_insensitive() -> None:
    assert resolve_environment({}, "PRODUCTION") is Environment.PRODUCTION


def test_eviction_is_on_in_the_deployment_default_and_off_in_the_managers_own() -> None:
    """**Two defaults that disagree on purpose — stated here so it is an arrangement, not drift.**

    `ManagerPolicy.eviction_enabled` defaults **off** so that constructing one directly, which
    only tests do, reproduces Phase 2 behaviour exactly: the loop parks a waiter on the clock
    for the manager's whole life, and a `FakeClock` test synchronising on `clock.sleepers`
    cannot distinguish it from the waiter it is waiting for.

    `ModelSettings.eviction_enabled` defaults **on**, because a deployment that never evicts a
    `WARM` model holds its weights forever. `bootstrap.container` carries the settings value to
    the manager, so the deployment path is the one that governs.

    The architecture revision's own complaint about `base.toml` was two machines described by
    one budget with nobody noticing. This is the same shape of hazard, which is why it gets an
    assertion rather than a comment.
    """
    assert ModelSettings(registry_root=Path("/models")).eviction_enabled is True
    assert ManagerPolicy().eviction_enabled is False
