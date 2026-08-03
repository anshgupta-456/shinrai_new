#!/usr/bin/env python3
"""Q4 — OS keychain / DPAPI round-trip probe (Stage 0)."""

from __future__ import annotations

import json
import sys
import uuid


def run() -> dict:
    out: dict = {"id": "Q4", "os": sys.platform, "status": "blocked", "detail": ""}
    label = f"shinrai-stage0-{uuid.uuid4().hex[:8]}"
    secret = b"shinrai-stage0-secret-v1"

    if sys.platform == "win32":
        try:
            import win32crypt  # type: ignore
        except ImportError:
            out["detail"] = "pywin32 (win32crypt) not installed — install before claiming Q4 on Windows"
            return out
        try:
            blob = win32crypt.CryptProtectData(secret, label, None, None, None, 0)
            unprotected = win32crypt.CryptUnprotectData(blob, None, None, None, 0)
            # pywin32 returns (description, data)
            plain = unprotected[1] if isinstance(unprotected, tuple) else unprotected
            ok = bytes(plain) == secret
            out["status"] = "pass" if ok else "fail"
            out["detail"] = (
                "DPAPI CryptProtectData/CryptUnprotectData round-trip"
                if ok
                else f"mismatch type={type(plain)} len={len(plain) if plain is not None else None}"
            )
        except Exception as exc:  # noqa: BLE001
            out["status"] = "fail"
            out["detail"] = str(exc)
        return out

    if sys.platform == "darwin":
        out["detail"] = "keyring/Security.framework probe not yet wired on this checkout — implement before claiming Q4"
        return out

    # linux
    try:
        import keyring  # type: ignore
    except ImportError:
        out["status"] = "blocked"
        out["detail"] = "keyring not installed — install libsecret backend before claiming Q4 on Linux"
        return out
    try:
        keyring.set_password("shinrai-stage0", label, secret.decode("utf-8"))
        got = keyring.get_password("shinrai-stage0", label)
        keyring.delete_password("shinrai-stage0", label)
        ok = got == secret.decode("utf-8")
        out["status"] = "pass" if ok else "fail"
        out["detail"] = "keyring round-trip"
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        # Headless GPU boxes often have no Secret Service — that is blocked, not a crypto fail.
        if "No recommended backend" in msg or "NoKeyringError" in type(exc).__name__:
            out["status"] = "blocked"
            out["detail"] = (
                "no OS Secret Service / libsecret session on this host — "
                "re-run on desktop linux or founder-waive; not a Stage 0 architecture NO-GO"
            )
        else:
            out["status"] = "fail"
            out["detail"] = msg
    return out


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
