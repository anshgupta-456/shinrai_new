from factory_model_policy import model_pool_decision, model_pool_turns, normalize_model_key


def test_model_aliases_and_complex_turn_order():
    assert normalize_model_key("12B") == "gemma12b"
    assert normalize_model_key("supernova") == "supernova7b"
    assert model_pool_turns(page_count=3, complexity="complex") == [
        "gemma12b",
        "supernova7b",
        "gemma26b",
    ]


def test_model_pool_filters_unavailable_models():
    assert model_pool_turns(
        page_count=3,
        complexity="complex",
        available={"gemma12b", "gemma26b"},
    ) == ["gemma12b", "gemma26b"]


def test_model_pool_escalates_on_disagreement_or_missing_model():
    rows = [
        {"model": "gemma12b", "ok": True, "status": "ready", "part_family": "plate"},
        {"model": "supernova7b", "ok": True, "status": "ready", "part_family": "bracket"},
        {"model": "gemma26b", "ok": True, "status": "ready", "part_family": "plate"},
    ]
    assert model_pool_decision(rows, ["gemma12b", "supernova7b", "gemma26b"]) == "escalate_to_26b_or_human"
    assert model_pool_decision(rows[:2], ["gemma12b", "supernova7b", "gemma26b"]) == "incomplete_model_pool"
