from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "knowledge-vault"))

from shinrai_knowledge_vault import VaultError, export_vault, gbrain_contract, import_turtle  # noqa: E402


class KnowledgeVaultTests(unittest.TestCase):
    def make_vault(self, root: Path) -> None:
        shutil.copy2(ROOT / "knowledge-vault" / "context.jsonld", root / "context.jsonld")
        (root / "project.md").write_text(
            """---
id: https://shinrai.shristyverse.com/factory/knowledge/project-001
type: "[[ShinraiFactoryProject]]"
label: Base plate project
approvalState: approved
hasRequirement: "[[requirement-001]]"
sourcePath: 01-source/drawing.pdf
---

Human-readable project summary.
""",
            encoding="utf-8",
        )
        (root / "requirement-001.md").write_text(
            """---
id: https://shinrai.shristyverse.com/factory/knowledge/requirement-001
type: "[[Requirement]]"
label: Plate thickness
approvalState: proposed
verbatim: 3.2t
normalized: 3.2 mm
confidence: medium
derivedFrom: "[[source-page-001]]"
---

Candidate extraction only.
""",
            encoding="utf-8",
        )
        (root / "source-page-001.md").write_text(
            """---
id: https://shinrai.shristyverse.com/factory/knowledge/source-page-001
type: "[[SourcePage]]"
label: Drawing page 1
approvalState: approved
sourcePath: 01-source/drawing.pdf
pageNumber: 1
---

Page evidence.
""",
            encoding="utf-8",
        )

    def test_export_import_round_trip_preserves_graph(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vault = base / "vault"
            out = base / "out"
            restored = base / "restored"
            out2 = base / "out2"
            vault.mkdir()
            restored.mkdir()
            self.make_vault(vault)
            first = export_vault(vault, out)
            shutil.copy2(vault / "context.jsonld", restored / "context.jsonld")
            imported = import_turtle(out / "data.ttl", restored)
            second = export_vault(restored, out2)
            self.assertEqual(first["subjects"], 3)
            self.assertEqual(imported["subjects"], 3)
            self.assertEqual(first["sha256"], second["sha256"])
            self.assertEqual(json.loads((out / "manifest.json").read_text())["triples"], 20)

    def test_factory_email_and_drawing_projection_keeps_japanese_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vault = base / "vault"
            vault.mkdir()
            shutil.copy2(ROOT / "knowledge-vault" / "context.jsonld", vault / "context.jsonld")
            (vault / "factory-project.md").write_text(
                """---
id: https://shinrai.shristyverse.com/factory/knowledge/factory-project-001
type: "[[ShinraiFactoryProject]]"
label: 6K用冷凍ユニット ベース板
approvalState: approved
sourcePath: 01-source/drawings/900-260624-TN-YO-57500001_0001.pdf
hasSourceDocument: "[[source-email-001]]"
hasRequirement: "[[requirement-thickness-001]]"
---

株式会社ニューアルテクノロジーからの図面メールを起点にしたレビュー準備済みプロジェクト。
""",
                encoding="utf-8",
            )
            (vault / "source-email-001.md").write_text(
                """---
id: https://shinrai.shristyverse.com/factory/knowledge/source-email-001
type: "[[SourceEmail]]"
label: 図面データ送付のお願い（6K用冷凍ユニット ベース板）
approvalState: approved
sourcePath: mail/inbox/message-001.eml
---

添付図面を自動取得した受信メール。
""",
                encoding="utf-8",
            )
            (vault / "requirement-thickness-001.md").write_text(
                """---
id: https://shinrai.shristyverse.com/factory/knowledge/requirement-thickness-001
type: "[[Requirement]]"
label: 板厚
approvalState: proposed
verbatim: 3.2t
normalized: 3.2 mm
confidence: medium
derivedFrom: "[[source-email-001]]"
---

候補抽出。人間確認まではCAD入力に使用しない。
""",
                encoding="utf-8",
            )
            manifest = export_vault(vault, base / "out")
            gbrain_contract(vault, "tenant-demo:factory", base / "gbrain.jsonl")
            contract = json.loads((base / "gbrain.jsonl").read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(manifest["subjects"], 3)
            self.assertEqual(contract["namespace"], "tenant-demo:factory")
            self.assertIn("6K用冷凍ユニット ベース板", contract["content"])

    def test_gbrain_contract_marks_only_approved_notes_cad_eligible(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vault = base / "vault"
            vault.mkdir()
            self.make_vault(vault)
            result = gbrain_contract(vault, "tenant-demo:factory", base / "gbrain.jsonl")
            rows = [json.loads(line) for line in (base / "gbrain.jsonl").read_text().splitlines()]
            self.assertEqual(result, {"namespace": "tenant-demo:factory", "records": 3, "approved": 2})
            self.assertEqual(sum(row["metadata"]["cad_eligible"] for row in rows), 2)
            self.assertTrue(all(row["namespace"] == "tenant-demo:factory" for row in rows))

    def test_rejects_symlinked_note_and_dangling_link(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vault = base / "vault"
            vault.mkdir()
            shutil.copy2(ROOT / "knowledge-vault" / "context.jsonld", vault / "context.jsonld")
            (vault / "bad.md").write_text(
                "---\nid: https://shinrai.shristyverse.com/factory/knowledge/bad\ntype: [[Missing]]\n---\n",
                encoding="utf-8",
            )
            with self.assertRaises(VaultError):
                export_vault(vault, base / "out")
            (vault / "real.md").write_text(
                "---\nid: https://shinrai.shristyverse.com/factory/knowledge/real\ntype: [[Real]]\n---\n",
                encoding="utf-8",
            )
            (vault / "link.md").symlink_to(vault / "real.md")
            with self.assertRaises(VaultError):
                export_vault(vault, base / "out2")


if __name__ == "__main__":
    unittest.main()
