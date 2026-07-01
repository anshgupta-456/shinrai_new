# FACTORY OpenSCAD render sidecar (:8421) — GPL tool isolation.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
FROM openscad/openscad:latest

RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip \
    && pip3 install --no-cache-dir fastapi uvicorn pydantic \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY server.py ./server.py

EXPOSE 8421
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8421"]
