#!/usr/bin/env python3
"""wipe_education_eval.py — delete Education chats, files, pending drafts.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Eval-only ns reset via the public API (DELETE files also unindexes GBrain and
drops blobs). Does not touch Corporate. Nothing is approved.

    python scripts/wipe_education_eval.py --config config.education.handwritten.yaml \
        --password-file %USERPROFILE%/.shinrai/operator-password
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

from run_grading_eval import http, login, resolve_login, yaml


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", type=Path, default=Path("config.education.handwritten.yaml"))
    ap.add_argument("--password-file", type=Path, default=None)
    args = ap.parse_args()
    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    be = cfg["shinrai"]["api_base"].rstrip("/")
    email, password = resolve_login(cfg["shinrai"]["auth"], args.password_file)
    token = login(be, email, password)
    H = {"Authorization": f"Bearer {token}", "X-Shinrai-Product": "education"}

    rejected = 0
    for status in ("pending", "approving"):
        st, lst = http("GET", f"{be}/agent/approvals?status={status}", headers=H, timeout=30)
        rows = (lst or {}).get("approvals") if isinstance(lst, dict) else []
        for row in rows or []:
            did = row.get("draft_id")
            if not did:
                continue
            http("POST", f"{be}/agent/reject", {"draft_id": did}, {**H, "Content-Type": "application/json"}, timeout=20)
            rejected += 1

    st, chats = http("GET", f"{be}/agent/chats", headers=H, timeout=30)
    chat_rows = (chats or {}).get("chats") if isinstance(chats, dict) else []
    chats_deleted = 0
    for row in chat_rows or []:
        cid = row.get("chat_id")
        if not cid:
            continue
        http("DELETE", f"{be}/agent/chats/{cid}", headers=H, timeout=20)
        chats_deleted += 1

    st, files = http("GET", f"{be}/agent/files", headers=H, timeout=60)
    file_rows = (files or {}).get("files") if isinstance(files, dict) else []
    files_deleted = 0
    for row in file_rows or []:
        fid = row.get("file_id")
        if not fid:
            continue
        http("DELETE", f"{be}/agent/files/{fid}", headers=H, timeout=30)
        files_deleted += 1

    _, chats2 = http("GET", f"{be}/agent/chats", headers=H, timeout=20)
    _, files2 = http("GET", f"{be}/agent/files", headers=H, timeout=20)
    left_c = len((chats2 or {}).get("chats") or []) if isinstance(chats2, dict) else "?"
    left_f = len((files2 or {}).get("files") or []) if isinstance(files2, dict) else "?"
    print(f"rejected_drafts={rejected} chats_deleted={chats_deleted} files_deleted={files_deleted}")
    print(f"remaining chats={left_c} files={left_f}")


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent.parent)
    main()
