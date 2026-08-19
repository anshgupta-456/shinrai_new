from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
BRINGUP = REPO / "ops" / "h200-spark-b1-bringup.sh"
REENABLE = REPO / "ops" / "h200-spark-reenable-aliases.sh"
BIND = REPO / "ops" / "spark-role-bind.sh"
FORBIDDEN = ("bge-m3", "bge-reranker-v2-m3", "gemma-4-26b-a4b-qat")


def test_b1_bringup_has_no_hardcoded_plugin_directories() -> None:
    text = BRINGUP.read_text(encoding="utf-8")
    for name in FORBIDDEN:
        assert name not in text, name
    assert "role_plan.py" in text
    assert "SHINRAI_MODEL_BINDINGS" in text
    assert "SHINRAI_ROLE_PLAN is not JSON" in text
    assert "SPARK_ROLE_PLAN" not in text


def test_reenable_script_has_no_hardcoded_plugin_directories() -> None:
    text = REENABLE.read_text(encoding="utf-8")
    for name in FORBIDDEN:
        assert name not in text, name
    assert "role_plan.py" in text
    assert "SHINRAI_ROLE_PLAN is not JSON" in text
    assert "SPARK_ROLE_PLAN" not in text


def test_role_bind_script_does_not_export_spark_config_keys() -> None:
    text = BIND.read_text(encoding="utf-8")
    assert "role_plan.py" in text
    assert "sidecar_bind_write.py" in text
    assert "SPARK_ROLE_PLAN" not in text
    assert "SPARK_BIND_ROLE" not in text
    assert "SHINRAI_ROLE_PLAN" in text
