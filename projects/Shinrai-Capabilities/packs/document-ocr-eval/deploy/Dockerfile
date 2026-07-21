FROM vllm/vllm-openai@sha256:b7a7be708c9a325107cdeddeba095e5637617716b3ab469c19d34759ec1afa39

ARG SHINRAI_SOURCE_BUILD_DIGEST
RUN printf '%s\n' "$SHINRAI_SOURCE_BUILD_DIGEST" | grep -Eq '^sha256:[0-9a-f]{64}$'

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/opt/shinrai/eval \
    HOME=/tmp/shinrai \
    XDG_CACHE_HOME=/tmp/shinrai/.cache \
    TORCH_HOME=/tmp/shinrai/.cache/torch \
    CUDA_CACHE_PATH=/tmp/shinrai/.cache/cuda \
    TRITON_CACHE_DIR=/tmp/shinrai/.cache/triton \
    USER=shinrai \
    LOGNAME=shinrai \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    HF_DATASETS_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    DO_NOT_TRACK=1 \
    TOKENIZERS_PARALLELISM=false

# The runtime resolves the fixed identity before model import. The evaluator is
# still non-root and receives a read-only root filesystem at execution time.
RUN getent group 65532 >/dev/null 2>&1 || printf 'shinrai:x:65532:\n' >>/etc/group; \
    getent passwd 65532 >/dev/null 2>&1 || printf 'shinrai:x:65532:65532:Shinrai evaluator:/tmp/shinrai:/usr/sbin/nologin\n' >>/etc/passwd

WORKDIR /opt/shinrai
RUN mkdir -p /evaluation/source /results \
    && chmod 0555 /evaluation /evaluation/source /results
COPY eval /opt/shinrai/eval
COPY policy /opt/shinrai/policy
COPY legal /opt/shinrai/legal
COPY deploy /opt/shinrai/deploy
RUN find /opt/shinrai -type f -exec chmod 0444 {} + \
    && chmod 0555 \
      /opt/shinrai/deploy/entrypoint.sh \
      /opt/shinrai/deploy/evaluate.sh \
      /opt/shinrai/eval/harness.py \
      /opt/shinrai/eval/verify_model.py

LABEL org.opencontainers.image.title="Shinrai Document OCR Evaluator" \
      org.opencontainers.image.vendor="SHRISTYVERSE G.K. / Built by Shinrai" \
      org.opencontainers.image.licenses="MIT AND Apache-2.0" \
      org.shinrai.lifecycle="evaluation-only" \
      org.shinrai.source-build-digest="$SHINRAI_SOURCE_BUILD_DIGEST" \
      org.shinrai.model-artifact-digest="sha256:df50435345a968e4603a579aac9a1e2fd7a25d98f6c06f6b83a2c814597d308a" \
      org.shinrai.base-image-digest="sha256:b7a7be708c9a325107cdeddeba095e5637617716b3ab469c19d34759ec1afa39" \
      org.shinrai.vllm-revision="7aaf016a14ef897f6840d70b27a84c2f20fb061e"

USER 65532:65532
ENTRYPOINT ["/opt/shinrai/deploy/entrypoint.sh"]
