# SHINRAI Factory

This is the canonical ownership view for the standalone Factory product. It
does not copy the pinned engine under `projects/Factory`; it identifies the
SHINRAI-owned product boundaries around that vendor implementation.

| Surface | Owner boundary |
| --- | --- |
| `FE` | Factory edition, mounted `/factory` routes, project workflow, and review UI |
| `BE` | Auth gateway, mail intake, project catalog, evidence promotion, and audit |
| `AI` | Shinrai Models gateway, OvisOCR2 document extraction, engineering skills, and future GBrain adapter |
| `Docs-Infra` | Compose, proxy, deploy, backup, contracts, architecture, and operations |

Public product surfaces use SHINRAI names. Vendor package names remain only at
explicit adapter, build, lockfile, and license boundaries. This is provenance,
not public branding.
