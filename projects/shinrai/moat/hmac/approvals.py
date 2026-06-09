"""approvals.py — SHINRAI HMAC approve-then-send moat (Python twin).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

REBUILT from the surviving spec anchor (save_generator_byte_parity_test.mjs)
after the data-loss event. This module is the byte-identical twin of
agentApprovals.ts — the moat depends on BOTH languages minting IDENTICAL
canonical-JSON bytes:

    token = b64url(canonical_json(payload)) + "." +
            b64url(hmac_sha256(secret, b64url_payload_ascii_bytes))

Verification recomputes the HMAC over the RECEIVED b64url payload string —
NEVER over a re-serialization. stdlib only: json, hmac, hashlib, base64,
datetime.
"""

import base64
import hashlib
import hmac
import json
import re
from datetime import datetime, timezone

# The FROZEN 10-member approval action union. NEVER widens (sacred invariant).
APPROVAL_ACTION_KINDS = (
    "email_send_reply_draft",
    "email_send_new_draft",
    "calendar_create_event",
    "calendar_update_event",
    "task_create",
    "task_update",
    "meeting_minutes_writeback",
    "vault_put",
    "grading_commit",
    "exam_publish",
)


class NonStringScalarPayload(Exception):
    """Raised when an approval payload carries a non-string scalar leaf."""


def _has_lone_surrogate(s):
    """True if the string carries any UTF-16 surrogate code point (U+D800..
    U+DFFF). In a Python str (code-point based) a valid astral character is a
    SINGLE code point above U+FFFF, so ANY surrogate-range code point is by
    definition lone/unpaired — exactly the set Node detects as an unpaired
    surrogate in its UTF-16 representation. Such a string is unrepresentable
    identically across the two languages (Node lossily substitutes U+FFFD via
    Buffer; Python str.encode('utf-8') RAISES), so the guard rejects it
    fail-closed on BOTH sides. Mirror of agentApprovals.ts hasLoneSurrogate.
    """
    for ch in s:
        if 0xD800 <= ord(ch) <= 0xDFFF:
            return True
    return False


def _assert_string_scalar_payload(payload):
    """Recursively require every LEAF of an approval payload to be a STRING.

    Objects (dicts) and arrays (lists) are walked; BOOLEAN leaves are admitted
    (the frozen vault_put shape carries dual_write=False, and True/False
    serialize byte-identically as true/false in both languages). Numbers and
    None are the cross-language serialization divergence class and are
    REJECTED with NonStringScalarPayload naming the offending key path. Any
    string (value OR object key) carrying an unpaired UTF-16 surrogate is also
    REJECTED fail-closed (see _has_lone_surrogate). Mirrors
    agentApprovals.ts assertStringScalarPayload exactly.
    """

    def walk(node, path):
        # bool first/explicit: bool is an int subclass in Python, and it is
        # an ADMITTED leaf here (unlike int/float).
        if isinstance(node, bool):
            return
        if isinstance(node, str):
            if _has_lone_surrogate(node):
                raise NonStringScalarPayload(
                    'lone UTF-16 surrogate in string leaf at "'
                    + (path if path != "" else "$")
                    + '" (unrepresentable identically across Node/Python'
                    + " — rejected fail-closed)"
                )
            return
        if isinstance(node, list):
            for i, item in enumerate(node):
                walk(item, path + "[" + str(i) + "]")
            return
        if isinstance(node, dict):
            for key in node:
                key_path = str(key) if path == "" else path + "." + str(key)
                if isinstance(key, str) and _has_lone_surrogate(key):
                    raise NonStringScalarPayload(
                        'lone UTF-16 surrogate in object key at "'
                        + key_path
                        + '" (unrepresentable identically across Node/Python'
                        + " — rejected fail-closed)"
                    )
                walk(node[key], key_path)
            return
        raise NonStringScalarPayload(
            'non-string scalar leaf at "'
            + (path if path != "" else "$")
            + '": '
            + ("null" if node is None else type(node).__name__)
            + " (approval payloads admit string leaves only)"
        )

    walk(payload, "")


def _normalize_negative_zero(value):
    """Normalize -0 / -0.0 to int 0, recursively, BEFORE json.dumps.

    Edge decisions (documented):
      * ANY zero-valued float (0.0 or -0.0) becomes int 0 — JavaScript has a
        single number type and String(-0) === String(0) === "0", so emitting
        "0.0" or "-0.0" on the Python side would be a byte-parity break.
      * int -0 cannot exist in Python (it parses to 0) — already canonical.
      * bools are returned as-is (True == 0 is False, but isinstance(True,
        int) holds — guard them before any numeric handling).
      * Non-zero floats ride json.dumps repr formatting; cross-language float
        formatting is NOT guaranteed and is unreachable on the mint path
        (the string-scalar guard rejects numeric leaves; the outer approval
        envelope carries integer timestamps only).
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, float) and value == 0.0:
        return 0
    if isinstance(value, list):
        return [_normalize_negative_zero(v) for v in value]
    if isinstance(value, dict):
        return {k: _normalize_negative_zero(v) for k, v in value.items()}
    return value


def canonical_json(value):
    """Deterministic canonical JSON, byte-identical to TS canonicalJson.

    Baseline: json.dumps(value, ensure_ascii=False, sort_keys=True,
    separators=(",", ":")) — which gives: keys sorted by Unicode code point,
    arrays in order, minimal escapes (backslash, quote, \\b \\t \\n \\f \\r,
    \\u00xx for other chars < 0x20), no solidus escaping, non-ASCII raw,
    true/false/null lowercase. -0/-0.0 normalized to 0 recursively before
    dumps (see _normalize_negative_zero for edge decisions).
    """
    return json.dumps(
        _normalize_negative_zero(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _b64url_encode(raw):
    """base64url WITHOUT padding (the token wire format)."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text):
    """Decode unpadded base64url (re-pad to a multiple of 4 first)."""
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


_STRICT_ISO_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:\d{2})$"
)


def _strict_iso_epoch_ms(s):
    """Parse a STRICT ISO-8601 UTC/offset timestamp to epoch milliseconds, or
    None (fail-closed). Byte-for-byte mirror of agentApprovals.ts
    verifyApprovalToken's nested strictIsoEpochMs.

    Accepts ONLY the canonical YYYY-MM-DDTHH:MM:SS(.fff)?(Z|±HH:MM) form and
    computes the instant with the civil-days algorithm — deliberately NOT
    datetime.fromisoformat (nor JS Date.parse), because those two accept
    DIFFERENT non-canonical strings (the verifier divergence the moat forbids).
    A missing timezone is REJECTED so there is no naive/local-vs-UTC ambiguity.
    """
    m = _STRICT_ISO_RE.match(s)
    if m is None:
        return None
    year = int(m.group(1))
    month = int(m.group(2))
    day = int(m.group(3))
    hour = int(m.group(4))
    minute = int(m.group(5))
    second = int(m.group(6))
    if month < 1 or month > 12 or day < 1 or day > 31 or hour > 23 or minute > 59 or second > 59:
        return None
    ms = int((m.group(7) + "000")[:3]) if m.group(7) else 0
    offset_min = 0
    tz = m.group(8)
    if tz != "Z":
        oh = int(tz[1:3])
        om = int(tz[4:6])
        if oh > 23 or om > 59:
            return None
        offset_min = (-1 if tz[0] == "-" else 1) * (oh * 60 + om)
    y = year - 1 if month <= 2 else year
    era = (y if y >= 0 else y - 399) // 400
    yoe = y - era * 400
    mp = month - 3 if month > 2 else month + 9
    doy = (153 * mp + 2) // 5 + day - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    days = era * 146097 + doe - 719468
    return (((days * 24 + hour) * 60 + minute) * 60 + second) * 1000 + ms - offset_min * 60000


def sign_approval_token(payload, secret):
    """Mint an approval token (mirror of TS signApprovalToken).

    String-scalar guard FIRST, then canonical_json(payload) → b64url (no
    padding) → HMAC-SHA256 over the b64url payload's ASCII bytes → b64url
    signature → "payload.sig".
    """
    _assert_string_scalar_payload(payload)
    b64_payload = _b64url_encode(canonical_json(payload).encode("utf-8"))
    sig = hmac.new(
        secret.encode("utf-8"), b64_payload.encode("utf-8"), hashlib.sha256
    ).digest()
    return b64_payload + "." + _b64url_encode(sig)


def verify_approval_token(token, secret):
    """Verify an approval token; returns the payload dict, or None (fail-closed).

    Recomputes HMAC-SHA256(secret, RECEIVED b64url payload bytes) and
    timing-safe-compares against the received b64url signature (no padding) —
    NEVER re-serializes the payload for verification. On signature match:
    JSON-parses the decoded payload, requires action_kind to be one of the
    frozen 10 and expires_at to be a non-past STRICT ISO-8601 timestamp
    (YYYY-MM-DDTHH:MM:SS(.fff)?(Z|±HH:MM); timezone REQUIRED), parsed
    deterministically (_strict_iso_epoch_ms) so Node and Python accept the
    EXACT same set of instants.
    """
    if not isinstance(token, str) or not isinstance(secret, str) or secret == "":
        return None
    parts = token.split(".")
    if len(parts) != 2 or parts[0] == "" or parts[1] == "":
        return None
    b64_payload, b64_sig = parts
    expected = hmac.new(
        secret.encode("utf-8"), b64_payload.encode("utf-8"), hashlib.sha256
    ).digest()
    expected_b64 = _b64url_encode(expected)
    if not hmac.compare_digest(
        expected_b64.encode("utf-8"), b64_sig.encode("utf-8")
    ):
        return None
    try:
        payload = json.loads(_b64url_decode(b64_payload).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    action_kind = payload.get("action_kind")
    if not isinstance(action_kind, str) or action_kind not in APPROVAL_ACTION_KINDS:
        return None
    expires_at = payload.get("expires_at")
    if not isinstance(expires_at, str):
        return None
    expires_ms = _strict_iso_epoch_ms(expires_at)
    if expires_ms is None:
        return None
    now_ms = datetime.now(timezone.utc).timestamp() * 1000
    if expires_ms <= now_ms:
        return None
    return payload
