# SHINRAI stack bring-up (Laptop + H200)

One command for the Era B laptop product plane + H200 AI tunnels + Factory CAD.

## Windows (recommended)

```powershell
cd "D:\Ansh Gupta\downloads\SHINRAI"
powershell -ExecutionPolicy Bypass -File ops\shinrai-stack-up.ps1 -Up
powershell -ExecutionPolicy Bypass -File ops\shinrai-stack-up.ps1 -Status
```

Optional Qwen VLM tunnel (`:8009` must be warm on H200):

```powershell
powershell -ExecutionPolicy Bypass -File ops\shinrai-stack-up.ps1 -Up -WithQwen
```

Stop Factory only:

```powershell
powershell -ExecutionPolicy Bypass -File ops\shinrai-stack-up.ps1 -DownFactory
```

## What it starts / verifies

| Layer | Ports | Notes |
|---|---|---|
| H200 tunnels | 8900 · 8910 · 8700 · 9010 · 8211 · 8209 · 8829 · (+8009) | SSH LocalForward |
| Core / FE / Hermes / GBrain | 3001 · 3137 · 8801 · 8210 | Starts if down |
| Factory CAD | 8420 · 8421 · 8422 | Docker Compose |
| Spark scheduler + KV | on H200 | Verified via `:8900` — not reimplemented |
| Qwen | 8009 | Optional; Factory fail-soft without it |

Does **not** use Product WS. Does **not** start Plugin Runtime / Marketplace.
