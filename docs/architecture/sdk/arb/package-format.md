---
title: Plugin Package Format
date: 2026-08-07
status: arb-design
authority: Phase 7.0.5 Extension ARB
---

# Plugin Package Format

> **Design only.** No package loader exists.

---

## 1. Artifact shape

Proposed container: **signed zip** (or tar.zst) with fixed layout:

```
shinrai-plugin-<id>-<version>.zip
├── MANIFEST.json          # required — machine contract
├── SIGNATURE.shinrai      # required — detached signature over canonical bytes
├── README.md              # required — human summary (EN; JA optional sibling)
├── LICENSE                # required
├── sbom.json              # required at Marketplace maturity; recommended earlier
└── payload/               # extension code + assets (opaque to Core)
    ├── entry              # declared entrypoint path relative to payload/
    └── ...
```

**Forbidden in package:**

- Embedded secrets, `.env`, private keys  
- Absolute host paths  
- Native host binaries without separate Founder-gated native policy (default: **deny native**)  
- Requests for capabilities outside the frozen catalogue  
- `"permissions": "*"` or equivalent unrestricted grants  

---

## 2. MANIFEST.json (normative fields)

```json
{
  "manifest_version": 1,
  "plugin_id": "com.example.meeting-helpers",
  "name": { "en": "Meeting Helpers", "ja": "会議ヘルパー" },
  "description": { "en": "…", "ja": "…" },
  "version": "1.2.0",
  "shinrai_sdk": ">=1.0.0 <2.0.0",
  "publisher": {
    "id": "com.example",
    "display": "Example K.K.",
    "homepage": "https://example.invalid"
  },
  "entry": {
    "runtime": "wasm | js-isolate | python-isolate",
    "path": "payload/main.wasm"
  },
  "capabilities": [
    { "id": "meeting.read", "optional": false },
    { "id": "brain.search", "optional": true }
  ],
  "permissions": {
    "network": "none",
    "filesystem": "none",
    "spawn": "none"
  },
  "dependencies": {
    "plugins": [],
    "min_core_phase": "7.1"
  },
  "products": ["corporate"],
  "resources": {
    "memory_mb_max": 256,
    "cpu_percent_max": 25,
    "wall_timeout_s": 30
  },
  "hash": {
    "alg": "sha256",
    "payload": "<hex of payload/ tree canonical hash>"
  }
}
```

### Field rules

| Field | Rule |
|---|---|
| `plugin_id` | Reverse-DNS; immutable across versions |
| `version` | Semver; unique per `plugin_id` |
| `shinrai_sdk` | Semver range intersecting host contract |
| `capabilities[].id` | Must ∈ Phase 7.0 catalogue |
| `permissions.network` | Default `none`; non-none is Founder-gated class |
| `products` | Subset of corporate/education/factory; never cross Edu⟂Corp |
| `entry.runtime` | Closed enum; unknown → install reject |

---

## 3. Metadata

Human + catalogue metadata (Marketplace later):

- Categories, screenshots (optional), support contact  
- Privacy statement URL  
- Changelog per version  
- Locale: EN+JA descriptions preferred for GA marketplace; EN required for install  

Registry stores: install time, enabling principal, last health, crash count.

---

## 4. Capabilities vs permissions

- **Capabilities** = SHINRAI product powers mediated by Core (`meeting.read`, …).  
- **Permissions** = sandbox host powers (`network`, raw FS, spawn). Default all `none`.  

A plugin may declare `brain.search` (capability) without any host filesystem permission — Core proxies the call.

---

## 5. Version & dependencies

- Plugin semver follows [compat model](compatibility.md).  
- `dependencies.plugins` initially **empty / unsupported** (no plugin-to-plugin graph in 7.1 v1).  
- Host rejects install if SDK range incompatible.

---

## 6. Signature

| Element | Design |
|---|---|
| Algorithm | Ed25519 (preferred) or equivalent modern sig |
| Signed bytes | Canonical archive hash (manifest + payload hash) |
| Trust store | Publisher keys provisioned by operator / Shristyverse root |
| Revocation | Deny list of key ids / package hashes checked at install + enable + boot |
| Unsigned packages | **Reject** (no “dev unsigned” in production profiles) |

`SIGNATURE.shinrai` binds publisher identity to artifact hash. Core never trusts unsigned community zips on enterprise profiles.

---

## 7. Validation checklist (install-time)

- [ ] Zip bomb / size limits  
- [ ] Path traversal in archive members  
- [ ] Manifest schema  
- [ ] Capability allowlist  
- [ ] Permission defaults  
- [ ] Signature + revocation  
- [ ] SDK range  
- [ ] Product allowlist  
- [ ] No secrets patterns in payload (heuristic scan)  

All fail → no registry commit.
