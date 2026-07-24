# SHINRAI DGX Spark On-Prem Deployment

Status: deployment blueprint

Updated: 2026-07-24

Target: one NVIDIA DGX Spark serving at least 20 authenticated SHINRAI users

## 1. Release contract

The DGX Spark deployment is a new hardware admission, not a byte-for-byte copy
of the RTX 6000 Ada WSL2 runtime.

The application, identity, product data, model weights, and release manifests
must retain their current immutable digests. The inference container must be
rebuilt for `linux/arm64` and the DGX Spark GPU, assigned a new image digest,
benchmarked, and admitted through the existing signed model-attestation
contract.

The accepted starting behavior is:

- one umbrella login backed by the primary identity database;
- short-lived Ed25519 assertions scoped to exactly one product;
- decoupled Corporate, Education, and Factory data stores;
- fair admission with per-principal limits;
- 20 continuous-batching slots at 32,768 tokens per slot;
- no connector effect without an explicit approval;
- Factory CAD remains `draft_non_manufacturing` until its separate release
  gates pass.

The Ada result is a functional baseline, not a Spark performance claim. The
Spark candidate is accepted only after the complete test matrix in section 8
passes on the target appliance.

## 2. Platform facts and migration consequences

DGX Spark uses a 20-core ARM64 CPU and an integrated Blackwell GPU with 128 GB
of unified memory. NVIDIA lists 273 GB/s memory bandwidth and 1 TB or 4 TB NVMe
options. It ships with DGX OS, Docker, and NVIDIA Container Runtime support.

These facts create four mandatory changes:

1. Every first-party and third-party image must resolve to `linux/arm64`.
2. Native Node, Python, SQLite, CAD, OCR, and CUDA dependencies must be rebuilt
   or proven to have ARM64 binaries.
3. The current CUDA inference image built for Ada cannot be promoted to Spark.
4. Memory admission must observe host available memory, swap pressure, and
   process resident memory in addition to CUDA metrics. On a unified-memory
   system, `nvidia-smi` can report framebuffer memory as unsupported and
   `cudaMemGetInfo` alone can understate allocatable memory.

NVIDIA's current porting guide identifies DGX Spark compute capability as
`121-real` and recommends CUDA Toolkit 13.0 or later. Record the actual target
versions during admission; do not assume a later OS update preserves the
initial toolchain.

## 3. Preflight and evidence capture

Run from a clean DGX Spark after initial setup and updates:

```bash
set -euo pipefail
uname -m
cat /etc/os-release
uname -r
nvidia-smi
nvcc --version
docker version
docker info
nvidia-ctk --version
free -h
swapon --show
lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINTS
```

Required results:

- `uname -m` is `aarch64`;
- Secure Boot and the supplied 240 W adapter are in use;
- the DGX OS, driver, CUDA, kernel, firmware, and container-toolkit versions
  are recorded in the deployment receipt;
- the model and Docker data roots are on the selected NVMe filesystem with
  sufficient headroom for the active image, two rollback images, model
  artifact, backup generation, and build cache;
- system time synchronization works before any signed assertion or model lease
  is issued;
- 10 GbE or the approved client LAN is configured; public ingress is not
  required for inference;
- Tailscale or the client-approved management network is restricted to
  operators.

Do not add the application operator to the unrestricted Docker group on a
client appliance. Use a narrowly controlled operations account or root-owned
systemd units.

## 4. ARM64 image and dependency admission

### 4.1 Inventory

For every image in the resolved Compose graph:

```bash
docker buildx imagetools inspect IMAGE@DIGEST
```

Reject the release if its manifest does not contain `linux/arm64`. Images
containing native addons must also pass an on-device startup test. This
includes:

- the SHINRAI Design portal, auth service, model proxies, agent runners, and
  product modules;
- Python wheels with compiled extensions;
- Node native modules;
- SQLite bindings and backup tooling;
- CadQuery/OpenCascade and Factory helper binaries;
- OCR, embedding, and reranking runtimes;
- Caddy and all operations helpers.

Pin deployment manifests by digest after admission. A multi-architecture tag
without a recorded manifest digest is not a release artifact.

### 4.2 Inference image

Build the pinned llama.cpp/TurboQuant source on DGX Spark or in an auditable
ARM64 cross-build:

```bash
cmake -S . -B build \
  -DGGML_CUDA=ON \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_CUDA_ARCHITECTURES=121-real
cmake --build build --config Release --parallel
file build/bin/llama-server
```

`file` must identify an ARM aarch64 executable. Run the binary in the final
container, not from the build tree. Capture:

- source commit and submodule revisions;
- base-image digest;
- compiler, CMake, CUDA, and linker versions;
- build arguments;
- SBOM and vulnerability scan;
- final image digest;
- model-file SHA-256;
- deterministic launch-command digest.

The current Ada image digest is evidence only. It must not be relabeled or
copied into the Spark release.

### 4.3 GPU runtime check

DGX Spark has the NVIDIA container runtime preconfigured. Verify it with a
pinned, Spark-compatible CUDA image:

```bash
docker run --rm --gpus=all \
  nvcr.io/nvidia/cuda:13.0.1-devel-ubuntu24.04 nvidia-smi
```

If an NGC image is used, confirm that its exact profile supports DGX Spark and
ARM64. Store NGC credentials outside Compose files and rotate them after
staging.

## 5. Data, identity, and filesystem migration

Create distinct encrypted backup generations for:

- primary identity SQLite database;
- Corporate domain volumes;
- Education domain volumes;
- Factory domain volumes and immutable evidence;
- Ed25519 public/private key material;
- protected product credential stores;
- model registry, artifact, launch contract, and signed attestation state;
- Caddy/TLS state when the client retains its hostname.

Migration sequence:

1. Stop writes or create an application-consistent SQLite backup.
2. Hash every archive and its manifest.
3. Restore into scratch volumes on Spark.
4. Run integrity checks and row-count invariants.
5. Verify permissions without changing key ownership or mode.
6. Start a candidate stack on an internal-only hostname.
7. Run cross-product replay and storage-isolation tests.
8. Keep the Ada appliance intact until Spark acceptance and rollback expiry.

Never place the primary identity private key in a product runtime. Product
containers receive only their scoped assertion and the issuer public key.

Recommended filesystem boundaries:

```text
/srv/shinrai/releases/<root-sha>/     immutable source/release manifest
/srv/shinrai/models/<artifact-id>/    immutable model artifact
/srv/shinrai/data/identity/           primary identity volume
/srv/shinrai/data/corporate/          Corporate volumes
/srv/shinrai/data/education/          Education volumes
/srv/shinrai/data/factory/            Factory volumes
/srv/shinrai/backups/                 encrypted, generation-scoped backups
/var/lib/docker/                      Docker data root
```

Do not combine these paths through symlinks. Validate mount sources with
`readlink -f`, reject path escape, and keep at least two known-good rollback
image digests.

## 6. Spark inference candidate

Start conservatively with the accepted functional shape:

```text
parallel slots:        20
context per slot:      32768
continuous batching:  enabled
KV policy:             unified
fair admission:        enabled
per-principal cap:     enforced
```

Do not copy Ada GPU memory thresholds. On Spark, the model, KV cache, CPU
services, filesystem cache, and GPU workloads share the same 128 GB pool.

For every candidate, capture:

- prompt-token and generated-token distributions;
- time to first token p50/p95/p99;
- inter-token latency p50/p95/p99;
- end-to-end latency p50/p95/p99;
- aggregate output tokens/second;
- active, deferred, rejected, cancelled, and timed-out requests;
- queue wait by principal;
- `/proc/meminfo`, swap in/out, major faults, OOM events, and process RSS;
- temperature, power, clocks, and throttling state;
- recovery after cancellation, client disconnect, and model-process restart.

Reject a configuration that meets throughput by swapping continuously,
starves interactive users, exceeds the configured request timeout, or causes
the OS OOM killer to act. Reduce context, slot count, or batch limits before
changing the model artifact.

Use the repository's inference benchmark and 20-user expo stress gates. A
passing slot count without 20 successful authenticated turns is insufficient.

## 7. Reliability and appliance startup

All long-running containers must have:

- `restart: unless-stopped`;
- a bounded healthcheck with start period, timeout, retries, and no secret
  output;
- memory, log-size, and file-descriptor limits appropriate to the service;
- read-only root filesystem and dropped capabilities where supported;
- product-private networks and no unnecessary published ports;
- digest-pinned images and mounted immutable release files.

Install the root-owned model-attestation refresh service and timer from the
exact release. The service must set `SHINRAI_WS_ROOT` to the same immutable
release that its `WorkingDirectory` and `ExecStart` reference. After every
`systemctl daemon-reload`, verify GPU access inside the inference container;
NVIDIA documents a container-toolkit issue where a daemon reload can make a
container lose requested GPUs on systems using systemd cgroups.

Storage reclamation must be allowlist-driven. Protect:

- the active image digest;
- the candidate digest;
- two rollback digests;
- all mounted volumes;
- the current and previous backup generation.

Never schedule an unbounded `docker system prune --all --volumes`.

## 8. Acceptance checklist

### Platform

- [ ] ARM64 preflight receipt is complete.
- [ ] Every image and native binary passes the ARM64 inventory.
- [ ] GPU access survives container restart and systemd daemon reload.
- [ ] Image, model, launch config, and source revisions are digest-bound.
- [ ] System clock, Secure Boot, storage encryption, and operator access meet
      client policy.

### Data and security

- [ ] All SQLite integrity checks and volume row-count invariants pass.
- [ ] Scratch restore drill passes before production cutover.
- [ ] Old sessions are revoked at cutover.
- [ ] Corporate, Education, and Factory assertions cannot be replayed across
      products.
- [ ] Product runtimes cannot resolve or mount sibling services or databases.
- [ ] No private signing key is present in a product container.

### Runtime

- [ ] Route/theme smoke passes for all declared routes.
- [ ] Corporate and Education real ACP agent probes persist artifacts.
- [ ] Corporate approval-gated mail/calendar and meeting journeys pass.
- [ ] Education grading/exam approval journeys pass.
- [ ] Factory launcher, origin, evidence, and CAD safety boundaries pass.
- [ ] Standalone extraction drill passes for all three products.
- [ ] Twenty simultaneous users complete 60 mode switches and 20 local
      inference turns with 20 unique sessions and no cross-product leak.
- [ ] Inference p95, throughput, queue fairness, memory pressure, and thermal
      results satisfy the client SLO.
- [ ] Model restart, host reboot, and network interruption recovery pass.
- [ ] A 24-hour exact-release soak completes without attestation expiry,
      unhealthy proxy, OOM, unbounded storage growth, or queue starvation.

### Cutover and rollback

Cut over only by changing the client-approved local DNS or reverse-proxy target.
Keep the Ada appliance and pre-cutover backup read-only and available until the
Spark soak and founder acceptance complete.

Rollback triggers include:

- any signature, membership, or cross-product isolation failure;
- an unrecoverable model attestation failure;
- a p95 or timeout regression beyond the accepted SLO;
- OOM, sustained swap thrash, thermal shutdown, or data-integrity failure;
- failed restore drill or missing audit evidence.

Rollback restores the previous endpoint and revokes sessions issued after the
failed cutover. Do not copy partially written Spark databases back to Ada.

## 9. Official platform references

- [NVIDIA DGX Spark hardware overview](https://docs.nvidia.com/dgx/dgx-spark/hardware.html)
- [NVIDIA DGX Spark current release notes](https://docs.nvidia.com/dgx/dgx-spark/release-notes.html)
- [NVIDIA DGX Spark known issues and unified-memory guidance](https://docs.nvidia.com/dgx/dgx-spark/known-issues.html)
- [NVIDIA DGX Spark porting and compilation guide](https://docs.nvidia.com/dgx/dgx-spark-porting-guide/porting/compilation.html)
- [NVIDIA Container Runtime for Docker on DGX Spark](https://docs.nvidia.com/dgx/dgx-spark/nvidia-container-runtime-for-docker.html)
- [NVIDIA Container Toolkit platform support](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/supported-platforms.html)
- [NVIDIA Container Toolkit installation guide](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html)
- [NVIDIA NGC guidance for DGX Spark](https://docs.nvidia.com/dgx/dgx-spark/ngc.html)
- [NVIDIA DGX Spark system recovery](https://docs.nvidia.com/dgx/dgx-spark/system-recovery.html)
