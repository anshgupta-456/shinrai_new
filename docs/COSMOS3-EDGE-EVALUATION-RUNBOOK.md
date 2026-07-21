# Cosmos3-Edge evaluation lane

Status: evaluation-only. This model is not a Shinrai Genius replacement and is
not admitted to Factory production work. It may only act as a read-only
physical-vision reviewer after the evaluation gate passes.

## 2026-07-21 WS result

The exact pinned BF16 reasoner loaded and executed on the RTX 6000 Ada. The
complete 11-case suite ran without early termination, but all 11 responses
failed the bounded Shinrai output contract with `contract_output_error`.
Consequently, semantic handwriting and spatial-3D accuracy were not scored:
the model produced no admissible source-linked observations, uncertainty, or
abstention records at the agent boundary.

Verdict: `rejected_contract_incompatible`. This is not evidence that the
upstream model has no native visual capability; it is evidence that this exact
release/configuration is not safe to plug into Shinrai. It remains unadmitted,
has no product route or agent tool, and has no CAD, approval, export, release,
write, or machine-control authority.

Canonical WS evidence:

```text
/home/dev/.shinrai/evaluations/physical-vision/cosmos3-edge/20260721T060623Z-2567464/report.json
sha256:f27439c94345675fa7a7812c7f08327f99c89b07523a322cb438cee720d797e4
```

The production restoration receipt passed model switching, signed attestation
refresh and verification, timer activation, public route/theme and real-agent
smokes, and all three product journeys. The accepted `shinrai-genius` and its
retrieval plane are healthy.

## Bound contract

- Upstream: `nvidia/Cosmos3-Edge`
- Revision: `6f58f6b4c91288838e60b6bcb2cc45d997e961de`
- WS path: `/mnt/d/models/cosmos3-edge/2026-07-20/6f58f6b4c91288838e60b6bcb2cc45d997e961de`
- Pack: `projects/Shinrai-Capabilities/packs/physical-vision`
- Artifact authority: the pack's tracked `model_contract` and complete
  `legal/model-provenance.json` inventory

The stager accepts no repository, revision, URL, or destination argument. It
downloads every inventory entry from the exact revision-pinned Hugging Face
resolve URL, verifies its byte length and SHA-256, writes
`.shinrai-artifact.json`, and publishes the snapshot with a same-filesystem
atomic rename. Its persistent hidden stage directory retains partial downloads
so a network interruption does not discard multi-gigabyte progress.

The Hugging Face CLI is deliberately bypassed because `hf download
nvidia/Cosmos3-Edge` stalled on this WS. No floating `main` URL is used.

WS D: is exposed to WSL as `v9fs`/`9p` (DrvFS semantics). Recursive chmod is
not a valid integrity signal there and has failed after complete downloads.
The stager therefore records `content_attested_ro_bind_required` on that
filesystem and relies on complete content hashes plus the evaluator's `:ro`
model bind and read-only root filesystem. On a native Linux filesystem, chmod
hardening remains mandatory and fails closed.

## Stage and verify

Run only from the clean canonical WS checkout:

```bash
cd /home/dev/projects/shinrai-ws
bash ops/ws-cosmos3-edge-stage.sh stage
bash ops/ws-cosmos3-edge-stage.sh verify
```

Staging is non-destructive. An invalid canonical destination is never replaced;
invalid partial files are retained with an `.invalid.<timestamp>` suffix for
diagnosis.

## Build prerequisite

Build the pack evaluator image before opening a maintenance window. Its tag is
derived from `images[0].source_build_digest`:

```text
shinrai/physical-vision-evaluator:<64-hex-source-build-digest>
```

The image must carry this exact label:

```text
org.shinrai.source-build-digest=sha256:<64-hex-source-build-digest>
```

The controlled wrapper refuses an absent, floating, caller-supplied, or
unlabelled image. It also refuses a missing or mismatched model attestation.

## Controlled offline evaluation

This is a maintenance-window command: Corporate, Education, and Factory agent
turns cannot use Shinrai Genius while the isolated evaluator owns the GPU.

```bash
cd /home/dev/projects/shinrai-ws
bash ops/ws-cosmos3-edge-evaluate.sh
```

The wrapper performs this fixed transaction:

1. verifies the staged 54-file snapshot and source-attested evaluator image;
2. acquires `/home/dev/.shinrai/active-gpu-model.lock`;
3. proves both llama.cpp slots are idle twice;
4. stops the root-owned model-attestation timer and only `llm-genius`;
5. runs the evaluator with no network, all capabilities dropped,
   `no-new-privileges`, a read-only root, read-only model/case mounts, and one
   bounded result mount;
6. validates the result as
   `shinrai.physical-vision.evaluation-report.v1` bound to the exact model
   revision and artifact digest;
7. on success, failure, or interruption, releases the maintenance lock and
   calls the existing `ops/ws-llm-switch.sh product` controller;
8. refreshes and verifies the signed model-runtime attestation, restarts and
   verifies the timer, then runs public route/theme, real-agent, and
   three-product journey smokes.

The wrapper accepts no image, shell command, URL, filesystem path, or evaluator
argument. Results and a production-restoration receipt live under
`/home/dev/.shinrai/evaluations/physical-vision/cosmos3-edge/<run-id>/`. They
contain model/evaluation metadata and scores, not prompts, drawings, or tenant
content.

The host snapshot is mounted at the model contract's exact container path,
`/models/nvidia/Cosmos3-Edge/6f58f6b4c91288838e60b6bcb2cc45d997e961de`.
The tracked smoke manifest and deterministically generated sources are mounted
under `/evaluation` read-only. Two existing, fixed WS evaluation corpora are
also overlaid read-only at `/evaluation/sources/synthetic` and
`/evaluation/sources/holdout`:

```text
/mnt/e/ai/datasets/factory/handwritten-sketch
/mnt/e/ai/datasets/factory/vlm-benchmark-20260703/gemma
```

These paths are constants, not caller inputs. The image never contains
customer images, and the report persists hashes and scores rather than source
pixels.

If restoration reports a failure, keep the maintenance window open and run the
same bounded recovery chain manually:

```bash
cd /home/dev/projects/shinrai-ws
bash ops/ws-llm-switch.sh product
bash ops/ws-model-runtime-attestation.sh refresh
bash ops/ws-model-runtime-attestation.sh verify
sudo -n systemctl start shinrai-model-attestation-refresh.timer
sudo -n systemctl is-active shinrai-model-attestation-refresh.timer
```

Do not promote the model based only on robotics positioning. The acceptance
report must separately measure printed technical drawings, English and Japanese
annotations, handwriting, hand-drawn geometry, multi-view spatial consistency,
CAD-render comparison, abstention, and hallucination. Cosmos3-Edge output is
advisory evidence only: it cannot write CAD, approve a drawing, control a
machine, export, or release manufacturing work.
