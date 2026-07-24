# SHINRAI Standalone Extraction Verification — 2026-07-24

## Result

**PASS** on the RTX 6000 Ada WSL2 appliance against exact root
`8ce9cd6ad2748bfd81801188ff08cc07897f3b77`.

Corporate, Education, and Factory each started as a fresh two-container
extraction boundary using the production `PrimaryIdentityStore`, a drill-only
Ed25519 keypair, one product membership, one identity SQLite volume, one
separate product SQLite volume, and one internal-only network.

## Verified boundaries

| Product | Real package contract | Fresh runtime | Sibling aliases rejected | Restart | Backup/restore |
|---|---:|---:|---:|---:|---:|
| Corporate | 8 services / 9 domain volumes | PASS | 6 / 6 | PASS | PASS |
| Education | 7 services / 8 domain volumes | PASS | 6 / 6 | PASS | PASS |
| Factory | 3 edition services / 1 edition volume plus independent Factory runtime | PASS | 6 / 6 | PASS | PASS |

The product runtime received only the Ed25519 public key and a short-lived,
product-scoped assertion. It did not mount the primary identity database. The
identity issuer did not mount the product database. The runtime image was
rejected unless it declared zero implicit Docker data volumes.

Each product runtime was restarted and re-probed without rerunning the one-shot
identity issuer. Its product-scoped SQLite database was then backed up, restored
into a fresh scratch volume, and queried successfully.

## Evidence

- WS report:
  `/home/dev/.shinrai/standalone-extraction-evidence/phase4-8ce9cd6a/report.json`
- File SHA-256:
  `7b262481f56481bcf484e9703214eba18ef71f8e75119f0df73ad3ee83538a02`
- Canonical report payload SHA-256:
  `bc2c6909fdd304ef889848a6a0dc7ab474ac9fd8056d70ccff39b08a4a868b6a`
- Cleanup result: zero generated containers, volumes, or networks remained.

This drill validates extraction identity, storage, network, restart, and
restore boundaries. Product-specific feature acceptance remains governed by
each edition's complete package tests and the live three-product journey smoke.
