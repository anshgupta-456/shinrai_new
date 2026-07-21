FROM vllm/vllm-openai@sha256:f0b9a0dc75a9fca3b6811e3279367b2d6a448055a000bfd13859587d74cef268

ARG SHINRAI_SOURCE_BUILD_DIGEST
RUN case "$SHINRAI_SOURCE_BUILD_DIGEST" in sha256:[0-9a-f][0-9a-f]*) ;; *) exit 64 ;; esac

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/opt/shinrai/service \
    HOME=/tmp/shinrai \
    XDG_CACHE_HOME=/tmp/shinrai/.cache \
    TORCH_HOME=/tmp/shinrai/.cache/torch \
    CUDA_CACHE_PATH=/tmp/shinrai/.cache/cuda \
    TRITON_CACHE_DIR=/tmp/shinrai/.cache/triton \
    USER=shinrai \
    LOGNAME=shinrai \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    DO_NOT_TRACK=1

# PyTorch resolves the runtime identity before importing its generation stack.
# Keep the evaluator non-root, but give the fixed UID/GID a real local identity
# so getpwuid() cannot fail inside the read-only, network-isolated container.
RUN getent group 65532 >/dev/null 2>&1 || printf 'shinrai:x:65532:\n' >>/etc/group; \
    getent passwd 65532 >/dev/null 2>&1 || printf 'shinrai:x:65532:65532:Shinrai evaluator:/tmp/shinrai:/usr/sbin/nologin\n' >>/etc/passwd

WORKDIR /opt/shinrai
COPY service/requirements.lock.txt /opt/shinrai/service/requirements.lock.txt
RUN python3 -m pip install --no-cache-dir --requirement /opt/shinrai/service/requirements.lock.txt

COPY service /opt/shinrai/service
COPY mcp /opt/shinrai/mcp
COPY eval /opt/shinrai/eval
COPY policy /opt/shinrai/policy
COPY legal /opt/shinrai/legal
COPY deploy /opt/shinrai/deploy
RUN find /opt/shinrai -type f -exec chmod 0444 {} + \
    && chmod 0555 /opt/shinrai/deploy/entrypoint.sh /opt/shinrai/deploy/evaluate.sh /opt/shinrai/eval/harness.py /opt/shinrai/mcp/server.py

LABEL org.opencontainers.image.title="Shinrai Physical Vision Evaluator" \
      org.opencontainers.image.vendor="SHRISTYVERSE G.K. / Built by Shinrai" \
      org.opencontainers.image.licenses="OpenMDW-1.1 AND Apache-2.0" \
      org.shinrai.lifecycle="evaluation-only" \
      org.shinrai.source-build-digest="$SHINRAI_SOURCE_BUILD_DIGEST" \
      org.shinrai.model-artifact-digest="sha256:cb8eb86258b9c4bc43e6949dff514f64f4f25fc0d3d68ac83fa4d49310a70b7f"

USER 65532:65532
ENTRYPOINT ["/opt/shinrai/deploy/entrypoint.sh"]
