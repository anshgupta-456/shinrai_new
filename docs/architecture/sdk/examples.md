---
title: SDK Examples
date: 2026-08-07
status: normative
---

# Examples

## Discover contract (flag on)

```http
GET /agent/sdk/v1/manifest
Authorization: Bearer <jwt>
X-Shinrai-Product: corporate
```

Response includes `contract_version`, `capabilities[]`, `public_apis[]`, `internal_apis[]`,
`events`, `versioning`, and `integrity` with `plugin_runtime: false`.

## Resolve one capability

```http
GET /agent/sdk/v1/capabilities/brain.search
Authorization: Bearer <jwt>
X-Shinrai-Product: corporate
```

```json
{
  "capability_id": "brain.search",
  "version": "1",
  "risk": "low",
  "executable_by_extension": false,
  "binds_to": "POST /agent/brain/search · /agent/brain-intel/*"
}
```

## First-party call (not an extension)

Use existing public routes, e.g. brain search or WR pipeline — never via a plugin host.
