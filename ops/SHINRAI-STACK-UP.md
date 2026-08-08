# SHINRAI stack bring-up (Laptop + H200)

**Preferred entry points:** see [SHINRAI-ONE-COMMAND.md](SHINRAI-ONE-COMMAND.md)

```powershell
# Laptop (Windows)
powershell -ExecutionPolicy Bypass -File ops\shinrai-laptop-up.ps1
powershell -ExecutionPolicy Bypass -File ops\shinrai-laptop-up.ps1 -Status

# H200 (SSH)
bash ops/shinrai-h200-up.sh
bash ops/shinrai-h200-up.sh --status
```

Low-level laptop orchestrator (same as laptop-up):

```powershell
powershell -ExecutionPolicy Bypass -File ops\shinrai-stack-up.ps1 -Up
powershell -ExecutionPolicy Bypass -File ops\shinrai-stack-up.ps1 -Status
```

### Factory VLM = Qwen (not Gemma)

- `FACTORY_VISION_BACKEND=qwen9b` / `FACTORY_WORKER_DEFAULT=qwen9b`
- Pipeline A first; warm `:8009` on demand (`-WithQwen` / `shinrai-h200-up.sh --with-qwen`)

Stop Factory only:

```powershell
powershell -ExecutionPolicy Bypass -File ops\shinrai-laptop-up.ps1 -DownFactory
```
