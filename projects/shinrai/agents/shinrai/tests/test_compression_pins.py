"""Never-compress pin for moat drafts and TRUST citations (E2.5)."""
from shinrai.compression_pins import is_protected_message


def test_approval_draft_json_is_protected():
    msg = {"role": "tool", "content": '{"__shinrai_approval_draft__": true, "draft_id": "d1"}'}
    assert is_protected_message(msg) is True


def test_grading_commit_tool_call_is_protected():
    msg = {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "function": {
                    "name": "grading_commit",
                    "arguments": '{"score":"12/20","per_question_json":"[]"}',
                }
            }
        ],
    }
    assert is_protected_message(msg) is True


def test_bbox_citation_hit_is_protected():
    msg = {
        "role": "tool",
        "content": '{"page_start": 2, "bbox": [0.1, 0.2, 0.3, 0.4], "text": "光合成"}',
    }
    assert is_protected_message(msg) is True


def test_ordinary_terminal_output_is_not_protected():
    msg = {"role": "tool", "content": "ran npm test, 47 lines, all green"}
    assert is_protected_message(msg) is False


def test_hostile_or_empty_never_crashes():
    assert is_protected_message(None) is False
    assert is_protected_message({}) is False
    assert is_protected_message({"content": 12}) is False
