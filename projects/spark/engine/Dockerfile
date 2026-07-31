# Spark engine image — the GPU-resident process: spark_engine (budget authority, IPC
# server) plus llama-server (the inference engine it spawns per LoadProfile.engine_args).
#
# MULTI-ARCH BY CONSTRUCTION. Both target boxes run this same Dockerfile:
#   hcd-dept-h200   x86_64, sm_90  (Hopper)   -- available now, metered via gpurun
#   DGX Spark       arm64,  sm_121 (Blackwell / GB10) -- the design's actual target
# `docker buildx build --platform linux/amd64,linux/arm64` selects the matching
# `nvidia/cuda` base per platform automatically; only SPARK_CUDA_SM needs to change
# per build (see the build commands in
# docs/implementation/spark-runtime-phase2-completion.md §6).
#
# DO NOT point this at an `l4t-*` (Jetson) image, which the previous version of this
# file did. DGX Spark is a server-class Grace-Blackwell board, not a Jetson module --
# L4T is the wrong NVIDIA product line entirely, independent of the CUDA-version
# question. `nvidia/cuda` ships a real multi-arch manifest (amd64 + arm64/sbsa) and is
# the correct base for both targets.
#
# Ubuntu 24.04 base (not 22.04): ships Python 3.12 as the system interpreter, so the
# venv that spark_engine runs in is built with the SAME glibc as the runtime stage.
# Building the venv against `python:3.12-slim` (Debian bookworm) and copying it into an
# Ubuntu 22.04 CUDA image, as the previous version of this file effectively risked,
# mixes glibc ABIs across the compiled extensions this project depends on
# (pydantic-core, cryptography) -- do not reintroduce that split.

# Two distinct ARG names, not one redeclared with two defaults: `docker build
# --build-arg CUDA_IMAGE_TAG=...` would otherwise override every `ARG CUDA_IMAGE_TAG=`
# in the file to the same value regardless of which stage declared it, silently
# collapsing the devel/runtime split. Override each independently if you ever need to.
#
# **BOTH must be declared HERE, before the first `FROM`.** An `ARG` declared inside a stage
# belongs to that stage, and a `FROM` is evaluated outside every stage — so a mid-file
# declaration is invisible to the `FROM` it was written for and the tag expands to the empty
# string. That failed as `FROM nvcr.io/nvidia/cuda: AS runtime` →
# `invalid reference format`, and only after both earlier stages had already been built.
ARG BUILD_CUDA_IMAGE_TAG=12.8.1-devel-ubuntu24.04
ARG RUNTIME_CUDA_IMAGE_TAG=12.8.1-runtime-ubuntu24.04

# --- Stage 1: build llama.cpp from source, CUDA-enabled ---------------------------------
FROM nvcr.io/nvidia/cuda:${BUILD_CUDA_IMAGE_TAG} AS llama-build

ARG SPARK_CUDA_SM=90
# H200 = 90 (Hopper). DGX Spark = 121 (GB10 / Blackwell). Set per build -- a job on the
# H200 cannot see a Spark and vice versa, so this cannot be autodetected, which is
# exactly why -DGGML_NATIVE=OFF is set below: it must not try.
#
# Verify BUILD_CUDA_IMAGE_TAG's toolkit against the DGX Spark's installed driver before
# trusting this default on that box (Blackwell/sm_121 support requires a CUDA version
# new enough to know the architecture exists; this has not been confirmed on target
# hardware, only on the H200 at sm_90 -- see the M0 spike).
ARG LLAMA_CPP_REF=afeebe103bd99cda8f5dfaefcabadf890db7fda7
# The llama.cpp commit to build. Accepts a commit SHA (short or full), a tag, or a branch --
# see the clone strategy below, which was changed specifically to allow a SHA.
#
# This is the FULL 40-character commit, read back out of the image that was actually built
# on the H200 2026-07-30 (`cat /opt/llama.cpp/commit`), so the pin and the artefact provably
# agree. Re-verify at any time with:
#
#   podman run --rm --entrypoint cat spark-engine:TAG /opt/llama.cpp/commit
#
# **OPEN: whether this equals the NATIVE llama.cpp build on that box is unconfirmed, and the
# evidence conflicts.** The native build's cmake output reported ggml 0.16.0 (ggml commit
# e3546c7) while this container's build emitted `libggml-cuda.so.0.17.0`, which says they are
# different commits -- yet the native `llama-server` self-reported `build 207 (afeebe1)`,
# whose short hash matches this one. One of those observations is from a stale moment. The
# single command that settles it, on the box:
#
#   git -C ~/ansh/llama.cpp rev-parse HEAD
#
# If that differs from the value above, decide deliberately which commit is the reference --
# the one whose FA/KV behaviour was actually measured -- and pin that. It matters because the
# Q3 KV coefficients and the quantized-KV kernel matrix are both properties of the build.
#
# History, because both prior values were wrong instructively: `b3999` was a release tag
# matching none of the recorded evidence and, as a 2024-era build number, predating Gemma 4
# entirely -- it would have produced an engine that silently could not load the model. The
# short `afeebe1` that replaced it worked but was not a reproducible pin.
#
# Bump deliberately, never to a moving branch: `master` here means an image nobody can
# reproduce, and the FA/KV kernel matrix is exactly the kind of thing that changes under one.

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential cmake git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Link against the CUDA driver STUB, because the real driver is not in this image.
#
# `libcuda.so.1` belongs to the NVIDIA *driver*, not the CUDA toolkit. No `nvidia/cuda`
# image contains it — the NVIDIA Container Toolkit bind-mounts the host's copy in at
# RUNTIME. So the final link of `llama-server` cannot resolve `libggml-cuda.so`'s
# `DT_NEEDED` entry and fails with a wall of `undefined reference to cuMemCreate`,
# `cuMemAddressReserve`, `cuDeviceGet`, … preceded by
# `warning: libcuda.so.1 ... not found`. Observed on the first real build of this image,
# hcd-dept-h200 2026-07-30, at 100 % — every object compiled, only the link failed.
#
# The `-devel` image ships a stub for precisely this purpose. The stub carries the right
# SONAME, so linking against it records a dependency on `libcuda.so.1` that the injected
# driver satisfies at runtime; `ld` just needs the `.so.1` name present at link time.
#
# **`libcuda.so.1` is an INDIRECT dependency, and that decides which knob works.** It is
# needed by `libggml-cuda.so`, not by the executable, and `ld` does not search `-L` paths
# when resolving the dependencies *of a shared library* — it uses, in order, `-rpath-link`,
# `-rpath`, `LD_RUN_PATH`, `LD_LIBRARY_PATH`, then the library's own RUNPATH and the default
# directories. Which is exactly what its warning is telling you when it says
# "try using -rpath or -rpath-link". So `LIBRARY_PATH` alone — which only becomes `-L` —
# does NOT fix this, and the first attempt at this fix failed for that reason.
#
# `-rpath-link` is therefore the load-bearing flag: it is link-time only and writes nothing
# into the binary, so the produced executable still resolves `libcuda.so.1` through the real
# driver the container toolkit injects. `-L` and `LIBRARY_PATH` are kept as belt and braces
# for anything that resolves it directly rather than transitively.
#
# **Never set `LD_LIBRARY_PATH` to the stubs directory, and never `-rpath` it** — those are
# RUN-time paths, and pointing the loader at a stub would shadow the real driver so every
# CUDA call executed against a library whose functions do nothing. That failure would look
# like a working container. The stub stays in this stage and is never copied to runtime.
ENV LIBRARY_PATH=/usr/local/cuda/lib64/stubs
ENV SPARK_CUDA_STUBS=/usr/local/cuda/lib64/stubs

# `ld` looks for the literal SONAME `libcuda.so.1`; the stub is shipped as `libcuda.so`, so
# the versioned name has to exist. `test -f` first so a moved stub path fails loudly here
# rather than as the same confusing wall of undefined references 10 minutes later.
RUN test -f "${SPARK_CUDA_STUBS}/libcuda.so" \
    && ln -sf "${SPARK_CUDA_STUBS}/libcuda.so" "${SPARK_CUDA_STUBS}/libcuda.so.1" \
    && echo "cuda driver stub linked: $(ls -l ${SPARK_CUDA_STUBS}/libcuda.so.1)"

WORKDIR /build/llama.cpp
# A blobless partial clone, then checkout -- NOT `clone --depth 1 --branch <ref>`.
#
# `--branch` accepts only a branch or tag name, so the previous form structurally could not
# pin a commit: pinning the build to the exact commit that was verified on hardware required
# changing how the source is fetched, not just the value of LLAMA_CPP_REF. `--filter=blob:none`
# keeps that cheap -- all commits and trees, file contents fetched lazily on checkout -- so this
# resolves a SHA, tag or branch alike without paying for full history.
RUN git clone --filter=blob:none https://github.com/ggml-org/llama.cpp.git . \
    && git checkout --detach "${LLAMA_CPP_REF}" \
    && git -c protocol.version=2 submodule update --init --recursive --depth 1 \
    && git rev-parse HEAD > /build/llama.cpp.commit \
    && echo "building llama.cpp at $(cat /build/llama.cpp.commit)"

# GGML_CUDA_FA_ALL_QUANTS=ON is not optional. SHINRAI serves quantized KV in production
# (-ctk q8_0 -ctv q4_0), and llama.cpp only compiles the Flash-Attention x KV-quant
# kernel matrix this flag opts into -- a default build has kernels for matched pairs
# only (q8_0/q8_0, f16/f16). Without it, boot fails at context creation with
# "quantized V cache was requested, but this requires Flash Attention", which was found
# on hcd-dept-h200 2026-07-29 running the naive command. See
# docs/implementation/spark-m0-engine-selection.md, Step 4 finding, for the full
# diagnosis and the discriminating test that isolates it.
#
# GGML_NATIVE=OFF: the build must target SPARK_CUDA_SM explicitly, never the build
# host's own detected architecture -- the two are frequently different boxes.
#
# NOTE ON THE BUNDLED WEB UI: this build reaches out to
# https://huggingface.co/buckets/ggml-org/llama-ui at configure time to fetch a static
# UI bundle ("Provisioning UI assets" in the build log). That is network egress during
# an image build for an on-prem product -- worth closing before this image ships to a
# client site, matching the zero-runtime-egress doctrine already applied to the OCR
# image (AGENTS.md, ingest). The exact CMake option to disable it has not been
# confirmed from this repository (llama.cpp is not vendored here); check the upstream
# CMakeLists at LLAMA_CPP_REF for an LLAMA_SERVER_*/GGML_*UI*-shaped flag before
# building an image meant for distribution, or vendor the dist tarball and point the
# build at a local mirror instead of huggingface.co.
# The linker flags are the CUDA-driver-stub fix; see the block near the top of this stage.
# `-rpath-link` is the one that resolves an INDIRECT dependency and is link-time only, so
# nothing about the stub is recorded in the produced binary.
RUN cmake -B build \
      -DCMAKE_BUILD_TYPE=Release \
      -DGGML_CUDA=ON \
      -DGGML_NATIVE=OFF \
      -DCMAKE_CUDA_ARCHITECTURES=${SPARK_CUDA_SM} \
      -DGGML_CUDA_FA_ALL_QUANTS=ON \
      -DCMAKE_EXE_LINKER_FLAGS="-L${SPARK_CUDA_STUBS} -Wl,-rpath-link,${SPARK_CUDA_STUBS}" \
      -DCMAKE_SHARED_LINKER_FLAGS="-L${SPARK_CUDA_STUBS} -Wl,-rpath-link,${SPARK_CUDA_STUBS}" \
    && cmake --build build -j --target llama-server \
    && ldd build/bin/llama-server | grep -E "libcuda|not found" || true

# --- Stage 2: the spark_engine Python control wrapper ------------------------------------
FROM nvcr.io/nvidia/cuda:${BUILD_CUDA_IMAGE_TAG} AS engine-build

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
      curl python3.12 python3.12-venv \
    && rm -rf /var/lib/apt/lists/*

RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:$PATH"

WORKDIR /build

# THE WHOLE WORKSPACE, not just the member. `engine/pyproject.toml` declares
# `shinrai-spark = { workspace = true }`, which resolves only when the workspace ROOT is
# present in the expected relative position — the root `pyproject.toml` is what names
# `engine` in `[tool.uv.workspace] members`. Copying the member manifest on its own made uv
# refuse outright:
#
#   `shinrai-spark` references a workspace in `tool.uv.sources` ...
#   but is not a workspace member
#
# The previous version then compounded that by hand-assembling a partial control plane —
# `COPY src/spark/interfaces` + `COPY src/spark/common` and nothing else. The engine's
# import contract also permits `spark.memory`, `spark.observability` and `spark.health`
# (see the import-linter contract "The engine depends on the contract, not on the control
# plane"), and it imports all three at boot, so that layout would have produced an image
# that built cleanly and died on its first import. Installing the real `shinrai-spark`
# distribution removes the guesswork about which modules to hand-copy.
COPY pyproject.toml uv.lock ./
COPY src ./src
COPY engine ./engine

ENV UV_PROJECT_ENVIRONMENT=/opt/venv
# `--frozen`      resolve from uv.lock and never re-resolve; the image must be reproducible.
# `--no-dev`      pytest/mypy/ruff have no business in a runtime image.
# `--no-editable` a workspace sync is EDITABLE by default, which would leave /opt/venv
#                 pointing into /build — a path that does not exist in the runtime stage.
#                 The venv has to be self-contained before it is copied out.
# `--package`     this member plus its dependencies.
# `--extra gpu`   **required, not optional here.** The extra is what provides `nvidia-ml-py`,
#                 and without it `NvmlDeviceProbe` cannot import a binding on ANY host — the
#                 container fails closed with `ModuleNotFoundError: No module named 'pynvml'`
#                 even when a GPU is present and healthy. Found by actually booting the image
#                 on the H200 2026-07-30: the refusal looked correct and was happening for
#                 entirely the wrong reason. The extra lives on the engine package precisely
#                 so the control-plane image never carries it (see engine/pyproject.toml).
RUN uv sync --frozen --no-dev --no-editable --python 3.12 --package spark-engine --extra gpu \
    && /opt/venv/bin/python -c "import spark_engine, spark.memory, spark.observability, spark.health; print('engine imports resolve')" \
    && /opt/venv/bin/python -c "import pynvml; print('nvml binding present:', pynvml.__name__)"

# --- HOW TO ACTUALLY RUN THIS IMAGE WITH A GPU --------------------------------------------
#
# The stage above explains why this image contains no driver: `libcuda.so.1` and
# `libnvidia-ml.so.1` belong to the NVIDIA *driver* and are injected at run time. Nothing
# recorded HOW to make that injection happen, so the first attempt was a bare
# `podman run --rm spark-engine:h200`, which fails as
# `pynvml.NVMLError_LibraryNotFound` out of `spark_engine.device` — the probe refusing to
# invent a device, which is the design working. Two separate things have to be true:
#
#   1. The process must hold a GPU allocation. On hcd-dept-h200 NVML is permission-gated, so
#      even `nvidia-smi` returns "Insufficient Permissions" outside `gpurun`.
#   2. The driver must be injected into the container.
#
# The correct form of (2) is CDI, and podman uses CDI rather than docker's `--gpus`:
#
#   sudo nvidia-ctk cdi generate --mode=nvml --output=/etc/cdi/nvidia.yaml   # once, as root
#   gpurun -g 1 sh -c 'podman run --rm \
#       --device nvidia.com/gpu=${CUDA_VISIBLE_DEVICES:-0} ... spark-engine:TAG'
#
# Pin the device rather than using `nvidia.com/gpu=all`: `bootstrap.py` builds
# `NvmlDeviceProbe()` with no argument and `device.py` defaults to `device_index=0`, with no
# env override. Inject every card and the engine sizes its KV pool against whichever one lands
# at container index 0, which need not be the one the scheduler allocated. Injecting only the
# allocated device makes it index 0 by construction.
#
# ⚠ NEITHER OF THOSE IS AVAILABLE TO AN UNPRIVILEGED USER ON hcd-dept-h200 (2026-07-31), and
# the reason is worth writing down because it looks like a fixable configuration problem for a
# long time before it turns out not to be. That box has podman **4.9.3**, which hardcodes its
# CDI search to `/etc/cdi` and `/var/run/cdi`; the `cdi_spec_dirs` containers.conf key that
# would point it at a user-writable directory postdates 4.9 and is silently ignored — verify
# with `strings $(command -v podman) | grep -i cdi_spec`, which returns nothing. Both scanned
# directories need root, and the account is not in sudoers. So generating a perfectly good spec
# into `~/.cdi/nvidia.yaml` still ends at `unresolvable CDI devices nvidia.com/gpu=0`.
#
# Installing `/etc/cdi/nvidia.yaml` is therefore an ADMIN REQUEST, not a workaround, and it is
# also what `docker-compose.yml` needs: its `deploy.resources.reservations.devices` block is
# docker/swarm syntax that podman-compose does not honour, so the engine service gets no GPU on
# this host either. Regenerate the spec after any host driver upgrade — it hard-codes versioned
# library paths (610.43.02 at the time of writing).
#
# STOPGAP for smoke-testing only, doing by hand what the toolkit would do — device nodes, plus
# each versioned library bind-mounted AT ITS SONAME PATH, which satisfies the loader without
# needing symlinks or `ldconfig` inside a read-only container:
#
#   D=/usr/lib/x86_64-linux-gnu
#   gpurun -g 1 sh -c "podman run --rm \
#     --device /dev/nvidia\${CUDA_VISIBLE_DEVICES:-0} --device /dev/nvidiactl \
#     --device /dev/nvidia-uvm --device /dev/nvidia-uvm-tools \
#     -v \$D/libnvidia-ml.so.610.43.02:\$D/libnvidia-ml.so.1:ro \
#     -v \$D/libcuda.so.610.43.02:\$D/libcuda.so.1:ro \
#     -v \$D/libnvidia-ptxjitcompiler.so.610.43.02:\$D/libnvidia-ptxjitcompiler.so.1:ro \
#     -v \$D/libnvidia-nvvm.so.610.43.02:\$D/libnvidia-nvvm.so.4:ro \
#     -e SPARK_ENGINE_ADDRESS=/tmp/engine.sock spark-engine:TAG"
#
# `libnvidia-ml.so.1` alone gets the probe past NVML; the rest are what libcuda needs once
# llama-server runs. Do not promote this to the deployment path: it bakes a driver version into
# a command line and breaks silently on upgrade. It exists to prove the image boots.
#
# Whichever route: the engine reads `SPARK_ENGINE_ADDRESS` immediately after the probe and
# exits without it, and a bare run still has no `/etc/spark` or `/models` mount. Compose is the
# real shape.
#
# --- Stage 3: runtime ---------------------------------------------------------------------
# `RUNTIME_CUDA_IMAGE_TAG` is declared with the other build args above the first `FROM`, not
# here — see the note there for why a stage-local declaration cannot reach this line.
FROM nvcr.io/nvidia/cuda:${RUNTIME_CUDA_IMAGE_TAG} AS runtime

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PATH="/opt/venv/bin:/opt/llama.cpp/bin:$PATH"

# Where `llama-server` finds its own shared libraries, which sit beside it in the same
# directory. This is a RUN-time path and it points at REAL libraries — never at the CUDA
# driver stubs from the build stage, which are deliberately not copied here: pointing the
# loader at a stub would shadow the injected driver and make every CUDA call a silent no-op.
ENV LD_LIBRARY_PATH=/opt/llama.cpp/bin

# `libgomp1` is the GNU OpenMP runtime, and ggml uses OpenMP for CPU threading. The `-devel`
# image gets it via `build-essential`; the `-runtime` image does not, so the binary dies with
# `libgomp.so.1: cannot open shared object file`. This project has paid for this exact library
# before — see the ingest/OCR image notes in AGENTS.md, which record `libgomp1` as a required
# addition on a slim base.
#
# `libcurl` is attempted under both the Ubuntu 24.04 name and the older one, and tolerated if
# absent: noble renamed several libraries with a `t64` suffix for the time_t transition, and a
# hard failure on a package name would break the build for a dependency the `ldd` assertion
# below can report precisely instead.
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3.12 libgomp1 \
    && (apt-get install -y --no-install-recommends libcurl4t64 \
        || apt-get install -y --no-install-recommends libcurl4 \
        || echo "libcurl not installed; the ldd assertion will report it if it is needed") \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -r spark && useradd -r -g spark -s /bin/false spark

# THE WHOLE `bin/` DIRECTORY, not just the executable. This llama.cpp links as a set of
# SHARED libraries — `libllama.so`, `libggml*.so` (including `libggml-cuda.so`), `libmtmd.so`,
# `libllama-common.so`, `libllama-server-impl.so` — all emitted into `build/bin` alongside the
# binary. Copying `llama-server` on its own produced an image whose engine could not start at
# all: `error while loading shared libraries: libllama-server-impl.so: cannot open shared
# object file`. Found by executing the binary on the H200 2026-07-30; a successful link says
# nothing about whether the artefact can RUN.
COPY --from=llama-build --chown=spark:spark /build/llama.cpp/build/bin/ /opt/llama.cpp/bin/
# The exact commit the binary came from, readable from inside the running container:
#   docker run --rm --entrypoint cat spark-engine:TAG /opt/llama.cpp/commit
# Recorded because "which llama.cpp is in this image" is otherwise unanswerable after the
# build cache is gone, and the FA/KV kernel matrix depends on the answer.
COPY --from=llama-build --chown=spark:spark /build/llama.cpp.commit /opt/llama.cpp/commit

# Fail the BUILD on a missing runtime library, listing all of them at once.
#
# Three separate defects in this image were each discovered by running it and hitting one
# missing dependency at a time — `libllama-server-impl.so`, then `libgomp.so.1` — with a full
# rebuild between each. `ldd` knows the whole answer immediately, so it is asked here.
#
# `libcuda.so.1` is excluded deliberately and is the one legitimate absence: it belongs to the
# NVIDIA driver and the container toolkit injects it at runtime. Anything else reported here is
# a genuinely incomplete image.
RUN missing="$(ldd /opt/llama.cpp/bin/llama-server 2>/dev/null | grep 'not found' | grep -v 'libcuda\.so\.1' || true)"; \
    if [ -n "$missing" ]; then \
      echo "INCOMPLETE IMAGE — llama-server cannot resolve:"; echo "$missing"; exit 1; \
    fi; \
    echo "llama-server runtime deps satisfied (libcuda.so.1 arrives via driver injection)"
COPY --from=engine-build --chown=spark:spark /opt/venv /opt/venv
# No source tree is copied. The `--no-editable` sync above put both distributions into the
# venv's site-packages, so a second copy of the sources would be a second, shadowing import
# path — and the one that wins would depend on `sys.path` ordering rather than on intent.

WORKDIR /app

# No writable path in the image itself. Model weights and the config directory arrive
# read-only, per docker-compose.yml; the only writable mount is the tmpfs scratch and
# the shared UDS socket volume, matching the same-shape control-plane image.
USER spark

# The venv interpreter by absolute path, not `python3.12` via PATH. The base image also has
# a system 3.12 at /usr/bin, and that one cannot see the venv's site-packages — so a PATH
# change anywhere (a base-image update, an orchestrator injecting env) would silently pick
# the interpreter with no `spark_engine` installed.
ENTRYPOINT ["/opt/venv/bin/python", "-m", "spark_engine"]
