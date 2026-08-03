# Desktop Stage 0 — platform spike harness

Authority: `docs/architecture/desktop-stage0-spike.md`

## Quick start (Windows)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
npm install

$env:PYTHONIOENCODING='utf-8'
.\.venv\Scripts\python harness\sudachi_parity.py
.\.venv\Scripts\python harness\keychain_roundtrip.py
npm run probe:sqlcipher
npm run probe:ipc:electron
```

## Quick start (linux / H200)

See **[H200.md](H200.md)** — one command:

```bash
bash scripts/run_stage0_linux.sh
```

Official results land in `results/stage0-<os>-YYYY-MM-DD.json`.

## Falsifiers

| ID | Harness |
|---|---|
| Q1 | `harness/sqlcipher_wal_mmap.mjs` (Core path: better-sqlite3-multiple-ciphers) |
| Q2 | `harness/sudachi_parity.py` (Python golden; native worker later) |
| Q3 | `harness/utility_process_electron.cjs` |
| Q4 | `harness/keychain_roundtrip.py` (DPAPI on win32 · keyring/libsecret on linux) |
