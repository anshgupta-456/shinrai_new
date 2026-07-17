# syntax=docker/dockerfile:1.7
# Built by Shinrai. Reproducible RTX 6000 Ada llama.cpp + TurboQuant runtime.

ARG CUDA_VERSION=12.8.1
ARG UBUNTU_VERSION=24.04

FROM nvidia/cuda:${CUDA_VERSION}-devel-ubuntu${UBUNTU_VERSION} AS build

ARG TURBOQUANT_REPOSITORY=https://github.com/TheTom/llama-cpp-turboquant.git
ARG TURBOQUANT_REVISION=f27268914e948aec208937e8b867a68d85f886ce

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential ca-certificates cmake git libssl-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
RUN git init \
    && git remote add origin "${TURBOQUANT_REPOSITORY}" \
    && git fetch --depth=1 origin "${TURBOQUANT_REVISION}" \
    && git checkout --detach FETCH_HEAD \
    && test "$(git rev-parse HEAD)" = "${TURBOQUANT_REVISION}"

RUN ln -s libcuda.so /usr/local/cuda/targets/x86_64-linux/lib/stubs/libcuda.so.1

RUN cmake -S . -B build \
      -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_CUDA_ARCHITECTURES=89 \
      -DCMAKE_EXE_LINKER_FLAGS="-Wl,-rpath-link,/usr/local/cuda/targets/x86_64-linux/lib/stubs" \
      -DGGML_CUDA=ON \
      -DGGML_NATIVE=OFF \
      -DLLAMA_BUILD_UI=OFF \
      -DLLAMA_USE_PREBUILT_UI=OFF \
      -DLLAMA_BUILD_TESTS=OFF \
      -DLLAMA_BUILD_SERVER=ON \
    && cmake --build build --config Release --target llama-server -j"$(nproc)"

FROM nvidia/cuda:${CUDA_VERSION}-runtime-ubuntu${UBUNTU_VERSION}

ARG TURBOQUANT_REPOSITORY=https://github.com/TheTom/llama-cpp-turboquant.git
ARG TURBOQUANT_REVISION=f27268914e948aec208937e8b867a68d85f886ce
ARG CUDA_VERSION=12.8.1

LABEL org.opencontainers.image.title="Shinrai Models llama.cpp TurboQuant" \
      org.opencontainers.image.description="Gemma 4 inference runtime built by Shinrai for NVIDIA Ada" \
      org.opencontainers.image.source="${TURBOQUANT_REPOSITORY}" \
      org.opencontainers.image.revision="${TURBOQUANT_REVISION}" \
      com.shinrai.runtime="llama.cpp-turboquant" \
      com.shinrai.cuda="${CUDA_VERSION}" \
      com.shinrai.cuda.architecture="89"

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY --from=build /src/build/bin/llama-server /app/llama-server
COPY --from=build /src/build/bin/lib*.so* /app/

ENV LD_LIBRARY_PATH=/app
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=180s --retries=6 \
  CMD curl -fsS http://127.0.0.1:8080/health || exit 1
ENTRYPOINT ["/app/llama-server"]
