# SHINRAI stack bring-up (Laptop + H200, 1 GPU)

**Preferred entry points:** see [SHINRAI-ONE-COMMAND.md](SHINRAI-ONE-COMMAND.md)

```powershell
# H200 (SSH)
bash ops/shinrai-h200-up.sh
bash ops/shinrai-h200-up.sh --status

# Laptop tunnel
powershell -ExecutionPolicy Bypass -File ops\shinrai-tunnel-up.ps1
powershell -ExecutionPolicy Bypass -File ops\shinrai-tunnel-up.ps1 -Watch

# Laptop product
powershell -ExecutionPolicy Bypass -File ops\shinrai-laptop-up.ps1
powershell -ExecutionPolicy Bypass -File ops\shinrai-laptop-up.ps1 -Status
```

One GPU: Spark + Unlimited-OCR share `gpurun`. Qwen/12B stay off. Product WS is never used.

Stop Factory only:

```powershell
powershell -ExecutionPolicy Bypass -File ops\shinrai-laptop-up.ps1 -DownFactory
```
