# WS BEAST REBUILD — complete cleanup → AI-dev beast from zero
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · 2026-06-10
> Founder directive: "cleanup the workstation completely and build from zero to make the
> workstation a beast for AI development projects, then start Shinrai in the WS with base in Mac."

## PRESERVE LIST (never touched by the cleanup)
- `E:` entirely — `/mnt/e/ai/*` (dataset home), `/mnt/e/archive/*` (incl. SayLine tar + LOCKED restic),
  `/mnt/e/shristyverse/backup-repo` (the restic repo that saved us), `/mnt/e/media`, `/mnt/e/mac-share`
  (leftovers, archived before D-wipe).
- `F:` entirely — `/mnt/f/restic-snapshots` (LOCKED — founder password pending), restic-cache, logs.
- `/mnt/d/projects/SayLine` — DIFFERENT active product; moved to `/mnt/e/archive/pre-beast-20260610/`
  during the wipe window, restored to `/mnt/d/projects/SayLine` after.
- `/mnt/d/restore-20260519/` → archived to E: (already pulled to Mac salvage/ + committed).
- `/mnt/d/secrets`, `/mnt/d/docs` → archived to E: before wipe.
- Windows side: untouched (OS, NVIDIA driver, OpenSSH, Tailscale).

## SEQUENCE
**B1 archive-don't-delete:** move the D: preserve items + `/mnt/e/mac-share` → `/mnt/e/archive/pre-beast-20260610/`.
**B2 docker zero:** stop/rm all containers, `docker system prune -a --volumes` (ollama/gemma-code = re-pullable).
**B3 WSL zero:** `wsl --shutdown` → `wsl --unregister Ubuntu-24.04` → fresh install with vhdx at `D:\WSL\`
  (modern `--location` flag if available; else export/import relocation). `.wslconfig`: memory=96GB,
  processors=majority, swap on D:.
**C1 bootstrap (ops/ws-bootstrap.sh — idempotent, the beast is CODE now):**
  base apt + dev tooling (git/gh/uv/bun/node-lts/restic/jq/btop/nvtop) · docker-ce (data-root in-distro,
  vhdx on D:) + nvidia-container-toolkit + `nvidia-smi` gate · dir skeleton
  `/mnt/d/{projects,models/{gemma4-qat,retrieval},forgejo,builds,cache,secrets,docs}` ·
  **Forgejo** (systemd binary, :3000, data `/mnt/d/forgejo`) ·
  **restic**: keep repo E: + init repo F2 (new password, founder-escrowed), daily campus timer +
  `campus-backup.sh` pre-destructive hook · docker networks (`llm-stack-net`, `shinrai-net`) ·
  port-bind doctrine: containers bind 127.0.0.1 except cloudflared-fronted (2026-06-09 hardening).
**C2 verify:** `campus-doctor.sh` — nvidia-smi in container, Forgejo 200, restic snapshot OK, networks present.
**D Shinrai start (Mac = base):** push `shristyverse` + `shinrai-frozen-oracle` + `factory` to Forgejo →
  WS clones under `/mnt/d/projects/` → ROADMAP P2 (models, llm-stack) onward.

## MOAT NOTE (P3 correction)
The May-19 snapshot PRE-DATES the HMAC moat (verified: no signApprovalToken/canonicalJson in the tree).
Unless the founder's locked restic repos open, the moat is REBUILT from: the surviving
`save_generator_byte_parity_test.mjs` (loads-real-source technique + token format + payload guards),
the documented contract (b64url(canonicalJson) + "." + b64url(hmac_sha256), 10 frozen action kinds,
string-scalar payloads), and agent knowledge — then byte-parity-gated between fresh Python/Node twins.
The frozen oracle still provides: genius, mcps (vault/rag/trust/vision/doc-io), backend/frontend patterns.
