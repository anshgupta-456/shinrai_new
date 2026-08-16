---
title: Version Compatibility Model
date: 2026-08-07
status: arb-design
authority: Phase 7.0.5 Extension ARB · Phase 7.0 versioning.md
---

# Version Compatibility Model

---

## 1. Three version planes

| Plane | Example | Owner |
|---|---|---|
| **SDK contract** | `1.0.0` (`/agent/sdk/v1`) | Shinrai |
| **Plugin package** | `1.2.0` in MANIFEST | Publisher |
| **Host programme** | Phase 7.1 runtime build | Shinrai |

Plugins declare `shinrai_sdk: ">=1.0.0 <2.0.0"`. Host accepts install iff intersection non-empty.

---

## 2. SDK versioning (unchanged from 7.0)

| Bump | Meaning |
|---|---|
| MAJOR | Breaking wire/auth/capability meaning; plugins must update range |
| MINOR | Additive capabilities/events/endpoints; old plugins keep working |
| PATCH | Docs / non-semantic |

Host **MINOR** bumps must not break plugins that only use prior capabilities.

---

## 3. Plugin compatibility

| Plugin change | Compat |
|---|---|
| Patch (bugfix, no new caps) | Compatible |
| Minor (optional new caps) | Compatible if host grants optional on enable |
| Major (required new caps / entry runtime change) | Requires re-install approval |
| Capability removal from manifest | OK; grants for removed caps revoked on update |
| Capability add (required) | Block enable until human approves |

**Host rule:** never silently expand grants on update.

---

## 4. Deprecation policy

1. Announce in SDK changelog + ARB note ≥ one **MINOR** ahead.  
2. Mark capability `deprecated` in catalogue (additive field later).  
3. Plugins using deprecated caps still run until **MAJOR** removal.  
4. Never deprecate: moat byte-parity, Edu⟂Corp, on-prem tenant data law.  
5. Internal APIs stay internal — deprecation of public surface does not promote internals.

---

## 5. Migration strategy

| Scenario | Action |
|---|---|
| SDK 1.x → 2.0 | Publishers ship new major; operators update; dual-run window optional |
| Plugin rollback | Per [lifecycle](lifecycle.md) rollback |
| Capability rename | Additive alias ≥ one minor; then deprecate old id |
| Host without Plugin Runtime | SDK manifest discovery still works; plugins remain non-executable |

---

## 6. Compatibility test gates (for future 7.1 CI)

- Install reject on incompatible `shinrai_sdk`  
- Unknown capability reject  
- Grant non-expansion on update  
- SSE/clients ignore unknown events (existing 7.0 rule)  

No CI hooks added in 7.0.5 (docs only).
