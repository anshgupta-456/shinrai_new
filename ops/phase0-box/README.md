# The Phase-0 STL gate box — the harness, as it actually runs

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Captured: **2026-09-09** from `saveenas@192.168.30.206` (`iiitd-X299-UD4-Pro`, Ubuntu 22.04),
where it lives in `~/temp_data/`.

These five files were written on the box and existed nowhere in git. They are recorded here so
the run is reproducible from the repo rather than from one machine's home directory.

## What runs where

The box is **shared** — other tenants own `:8000` (`synglue`) and `:1026`. Everything below is
confined to `~/temp_data` and the factory containers.

| | |
|---|---|
| `start_vlm_native.sh` | Qwen3.5-9B + mmproj on **`:8009`**, native `llama.cpp` (not Spark, not docker) |
| `start_ocr_ingest.sh` | PaddleOCR **`:8829`** (CPU, `japan,en`, det 2880) then shinrai_ingest **`:8209`** |
| `compose.override.yml` | renames the compose services to `td-api` / `td-render` / `td-compile` |
| `factory.env` | the wiring the API is started with — see below |
| `run_gate.sh` | `eval/run_stl_gate.py` over `~/temp_data/stl`, against `:8420`, into `gate_out_<ts>/` |

The API itself is `deploy/product/docker-compose.factory-cad.yml` service `factory`, built from
`projects/shinrai/factory` with `api/Dockerfile`. **The code is baked into the image**, so changing
the pipeline means rebuilding and recreating the container — editing the host tree alone does nothing.

## What `factory.env` is actually saying

It carries no secrets; every value is a loopback or docker-gateway URL. Three of them are
load-bearing decisions rather than defaults:

- **Vision/QA/designer/conductor all point at `:8009`**, the native llama-server. The compose file
  defaults these to Spark `:8083`; this box has no Spark.
- **`FACTORY_SPARK_URL` and `SHINRAI_SPARK_URL` are empty on purpose.** The compose uses
  `${VAR-default}` (no colon) for exactly these two, so an empty value is preserved rather than
  replaced — which is the only way to turn Spark off. With a base URL set, `ensure_factory_vlm_ready`
  demands a Spark token and refuses the call before making it.
- **Unlimited-OCR is disabled by pointing it at `http://127.0.0.1:1` with a 3 s timeout.** The lane
  is fail-soft, so an unreachable URL is the supported way to switch it off; `FACTORY_DIRECT_OCR_URL`
  (`:8829`) is what actually reads the drawings.

## The corpus is not here

`run_gate.sh` reads `~/temp_data/stl` — the customer drawing + STL pairs. Those are proprietary
third-party data and are gitignored (`.gitignore:118`, `cad_drawings/`), same doctrine as
`salvage/`: on disk and in backup, never in git or on GitHub. The local copy lives in
`cad_drawings/stl/`. Truth for scoring is `projects/shinrai/factory/eval/corpus/drawing_truth.json`,
which **is** tracked — three of the five pairs are assemblies or other parts, so the STL beside a
drawing is not necessarily the drawn part.

## Last recorded run

`docs/factory/phase0-2026-09-09/` holds the 2026-09-07 22:53 gate output as captured. It predates
`93245f10`, so it is a baseline to beat, not a result for the current code.
