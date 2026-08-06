"""Hermetic B6 mint path: unsigned ActionIntent when SHINRAI_MOAT_UNSIGNED_INTENT=1."""
from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

_AGENTS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "agents"))
_HERMES = os.path.join(_AGENTS, "hermes")
for p in (_AGENTS, _HERMES):
    if p not in sys.path:
        sys.path.insert(0, p)


class TestUnsignedMint(unittest.TestCase):
    def tearDown(self):
        os.environ.pop("SHINRAI_MOAT_UNSIGNED_INTENT", None)
        os.environ.pop("MOAT_SECRET", None)

    def test_unsigned_emits_intent_without_token(self):
        os.environ["SHINRAI_MOAT_UNSIGNED_INTENT"] = "1"
        os.environ["SHINRAI_PRODUCT"] = "corporate"
        os.environ.pop("MOAT_SECRET", None)

        from shinrai.tools import _mint

        with mock.patch(
            "gateway.session_context.get_session_env",
            return_value="tenant-a",
        ):
            raw = _mint.mint_draft(
                "email_send_new_draft",
                "Send note",
                "Draft an email",
                {"to": "a@b.c", "subject": "hi", "body": "hello"},
            )
        payload = json.loads(raw)
        self.assertTrue(payload.get("__shinrai_action_intent__"))
        self.assertNotIn("token", payload)
        self.assertNotEqual(payload.get("__shinrai_approval_draft__"), True)
        self.assertEqual(payload["tenant_id"], "tenant-a")
        self.assertEqual(payload["product"], "corporate")
        self.assertRegex(payload["draft_id"], r"^draft_[0-9a-f]{32}$")

    def test_signed_path_still_requires_secret(self):
        os.environ.pop("SHINRAI_MOAT_UNSIGNED_INTENT", None)
        os.environ["SHINRAI_PRODUCT"] = "corporate"
        os.environ.pop("MOAT_SECRET", None)

        from shinrai.tools import _mint

        with mock.patch(
            "gateway.session_context.get_session_env",
            return_value="tenant-a",
        ):
            raw = _mint.mint_draft(
                "email_send_new_draft",
                "Send note",
                "Draft",
                {"to": "a@b.c"},
            )
        payload = json.loads(raw)
        self.assertIn("MOAT_SECRET", payload.get("error", ""))


if __name__ == "__main__":
    unittest.main()
