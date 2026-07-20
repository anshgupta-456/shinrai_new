FROM python:3.12.13-slim-trixie@sha256:57cd7c3a7a273101a6485ba99423ee568157882804b1124b4dd04266317710de

ARG CAD_RUNTIME_LOCK_SHA256=2bb0ae915c31a558bc9797a46ddbb291f78bb452042d1219a1e5be3467c338dc
COPY requirements.lock /tmp/requirements.lock
RUN sed -ri \
      -e 's|URIs: http://deb.debian.org/debian$|URIs: http://snapshot.debian.org/archive/debian/20260713T000000Z|' \
      -e 's|URIs: http://deb.debian.org/debian-security$|URIs: http://snapshot.debian.org/archive/debian-security/20260713T000000Z|' \
      /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Check-Valid-Until=false update \
    && apt-get install -y --no-install-recommends libgl1=1.7.0-1+b2 \
    && rm -rf /var/lib/apt/lists/* \
    && echo "${CAD_RUNTIME_LOCK_SHA256}  /tmp/requirements.lock" | sha256sum -c - \
    && pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: --require-hashes -r /tmp/requirements.lock \
    && rm /tmp/requirements.lock \
    && groupadd --gid 1001 shinrai \
    && useradd --uid 1001 --gid 1001 --no-create-home --shell /usr/sbin/nologin shinrai

WORKDIR /app
COPY server.py /app/server.py
COPY vendor/text-to-cad-0.3.9/LICENSE \
    vendor/text-to-cad-0.3.9/PROVENANCE.json \
    vendor/text-to-cad-0.3.9/README-SHINRAI.md \
    /opt/shinrai/vendor/text-to-cad-0.3.9/
COPY vendor/text-to-cad-0.3.9/cadpy/__init__.py \
    vendor/text-to-cad-0.3.9/cadpy/glb_mesh_payload.py \
    vendor/text-to-cad-0.3.9/cadpy/glb_topology.py \
    vendor/text-to-cad-0.3.9/cadpy/metadata.py \
    vendor/text-to-cad-0.3.9/cadpy/selector_types.py \
    vendor/text-to-cad-0.3.9/cadpy/step_hash.py \
    vendor/text-to-cad-0.3.9/cadpy/step_scene.py \
    /opt/shinrai/vendor/text-to-cad-0.3.9/cadpy/
ENV HOME=/tmp \
    XDG_CACHE_HOME=/tmp/.cache \
    PYTHONPATH=/opt/shinrai/vendor/text-to-cad-0.3.9 \
    SHINRAI_CAD_RUNTIME_LOCK_SHA256=sha256:2bb0ae915c31a558bc9797a46ddbb291f78bb452042d1219a1e5be3467c338dc
USER shinrai
EXPOSE 7470
CMD ["python3", "/app/server.py"]
