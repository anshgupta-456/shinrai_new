"""test_factory_home_toolsets.py — the Factory home reads Factory's files, and offers no other product's tools.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Until 2026-11-27 the Factory home listed the mail, vault and Brain toolsets but not ``shinrai_files_read``
(``files_list`` / ``file_read``): asked about a file in Factory's Files, the Factory assistant on Hermes could search
the Brain but not open the file. Hermes is the Factory assistant's rollback runtime since it moved to the harness
gateway, which has those tools, so both must offer them. Calendar, meetings, grading and exams stay other products'.
"""
from __future__ import annotations

import re
from pathlib import Path

_MK_HOME = Path(__file__).resolve().parents[2] / "runtime" / "mk-home.sh"


def _factory_toolsets() -> set[str]:
    text = _MK_HOME.read_text(encoding="utf-8")
    branch = re.search(r'elif \[\[ "\$PRODUCT" == "factory" \]\]; then(.*?)\n(?:else|fi)\b', text, re.S)
    assert branch, "the factory branch of mk-home.sh was not found"
    lists = re.findall(r"TOOLSET_LINES=\(([^)]*)\)", branch.group(1))
    assert len(lists) == 1, lists
    return set(lists[0].split())


def test_factory_home_reads_its_mail_files_and_brain() -> None:
    assert {"shinrai_inbox_read", "shinrai_files_read", "shinrai_brain"} <= _factory_toolsets()


def test_factory_home_offers_no_other_products_tools() -> None:
    other = {"shinrai_calendar", "shinrai_calendar_read", "shinrai_meetings", "shinrai_grading", "shinrai_exams"}
    assert _factory_toolsets() & other == set()
