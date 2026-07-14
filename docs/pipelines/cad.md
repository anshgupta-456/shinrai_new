---
title: CAD Pipeline (Data Flow)
tags:
  - factory
  - cad
  - pipeline
  - step
---

# CAD Pipeline (Data Flow)

From a validated **SketchIR** to shippable CAD artifacts. Subsystem detail lives in
[Architecture → CAD](../architecture/cad.md); this page follows the artifacts.

## Flow

```mermaid
sequenceDiagram
    participant API as Factory API :8420
    participant K as kernel (in-process)
    participant CV as compile_verify
    participant R as render :8421
    participant C as compile :8422
    participant M as mesh (optional)

    API->>K: resolve(ir) → ResolvedModel
    K->>K: emit_openscad → model.scad
    K->>K: emit_cadquery → build.py
    K->>K: emit_dxf → profile.dxf
    K->>CV: verify scad (openscad syntax) + build.py (ast.parse)
    CV-->>K: {ok} — else job fails here
    API->>R: POST /render {scad, include_stl}
    R-->>API: preview.png + model.stl
    API->>C: POST /compile {cadquery, dxf}
    C-->>API: model.step (AP242) + DXF + metrics.json
    API-->>M: POST image (fail-soft)
    M-->>API: preview_mesh.glb (or nothing)
    API->>API: _finalize_readiness → draft / review_required / quote_ready
```

## Artifacts

| Artifact | Producer | Purpose |
|---|---|---|
| `model.scad` | `emit_openscad.py` | human-auditable script CAD; drives render |
| `preview.png`, `model.stl` | render sidecar (xvfb OpenSCAD) | cockpit preview + mesh |
| `build.py` | `emit_cadquery.py` | parametric CadQuery source |
| `model.step` | compile sidecar (`cq.exporters`, **AP242**, fallback AP214) | B-Rep solid for CAM/customers |
| `profile.dxf` | `emit_dxf.py` (R12) or compile sidecar (face DXF wins) | 2D laser/CAM, bend-allowance flat pattern |
| `metrics.json` | compile sidecar | solid metrics for QA/quoting |
| `preview_mesh.glb` | TRELLIS.2 mesh sidecar (opt-in) | neural reference preview only |

## quote_ready

`quote_ready` ⇔ `status=ready` ∧ zero HARD clarify codes ∧ no review notes ∧
**scad + stl + step + dxf all present**. See
[Architecture → CAD → quote_ready gating](../architecture/cad.md#quote_ready-gating).

## Example artifact fetch

```bash
BASE=http://localhost:8420; T="X-Shinrai-Tenant: tenant-factory-0001"
curl -s  -H "$T" $BASE/jobs/$ID/ir        # SketchIR JSON
curl -s  -H "$T" $BASE/jobs/$ID/scad      # OpenSCAD source
curl -sO -H "$T" $BASE/jobs/$ID/step      # AP242 STEP
curl -sO -H "$T" $BASE/jobs/$ID/dxf       # R12 DXF
```

## Failure behavior

- `compile_verify` failure → job fails **before** any sidecar call (surface the stderr).
- Render or compile failure → job `failed` at that stage; mesh failure is ignored.
- `FACTORY_COMPILE_ENABLED=0` → STEP lane off (job can still reach `ready`, but never
  `quote_ready` since the STEP artifact is missing).

## Related

- [Architecture → CAD](../architecture/cad.md) · [Factory pipeline](factory.md)
- [Services → Render](../services/render.md) · [Services → Compile](../services/compile.md)
- [Factory API](../api/factory.md)
