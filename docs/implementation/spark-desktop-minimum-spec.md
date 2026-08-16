---
title: SHINRAI Desktop — minimum machine specification
description: Published minimum and recommended client hardware for local-first desktop.
date: 2026-08-03
last_updated: 2026-08-03
---

# Desktop minimum machine specification

**Authority:** [desktop-runtime §1.5](../architecture/desktop-runtime.md) · Phase 6 Stage 12

| Tier | Cores | RAM | Disk |
|---|---:|---:|---|
| **Minimum** | 4 | **8 GB** | 10 GB free |
| **Recommended** | 8 | **16 GB** | SSD |

## Footprint targets (enforced in CI)

Product-plane RSS only (Main · Renderer · shinrai-core / workers). Chromium system
utilities count toward hard ceiling / `total_rss`, not these lines.

| State | Target RSS |
|---|---:|
| Idle, no workspace | ≤ 260 MB |
| One workspace, 20k chunks, idle | ≤ 420 MB |
| Active chat with retrieval | ≤ 700 MB |
| Hard ceiling before forced unload | 1.6 GB (excl. evictable mappings) |

Publish this before the first enterprise pilot. Unstated requirements get blamed onto 4 GB fleet laptops.
