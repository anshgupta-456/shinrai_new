# Factory Infra And Docs

Owned surface: deployment, ingress, durable volumes, backup, restore, release
contracts, and architecture.

- Runtime: Shinrai Design Factory edition
- Operations: Factory deployment and backup scripts
- Architecture: `docs/FACTORY-INTAKE-ARCHITECTURE.md`
- Roadmap: `docs/FACTORY-ROADMAP-2026-07-14.md`

Runtime resource names are migration-sensitive. Renaming an existing volume or
Compose project requires a verified backup, restore rehearsal, and explicit
data migration; branding alone never justifies losing state.
