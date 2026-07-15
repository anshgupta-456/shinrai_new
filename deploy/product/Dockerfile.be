# shinrai-core-be — Express+TS, ns-gated stores, moat landing gate.
FROM node:22-bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends python3 make g++ ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/projects/shinrai

COPY projects/shinrai/package.json projects/shinrai/package-lock.json ./
COPY projects/shinrai/tsconfig.base.json ./
COPY projects/shinrai/BE/package.json ./BE/
COPY projects/shinrai/moat ./moat
COPY projects/shinrai/events ./events
COPY projects/shinrai/agents/shinrai/personas ./agents/shinrai/personas
COPY projects/shinrai/BE ./BE

RUN npm ci --workspace=BE

ENV PORT=3001
EXPOSE 3001
WORKDIR /app/projects/shinrai/BE
CMD ["npx", "tsx", "src/server.ts"]
