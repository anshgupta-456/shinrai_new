ARG NODE_IMAGE=docker.io/library/node:24-alpine3.21@sha256:b8f7c9056af700568c1ce76173f1c93743fb64ca1343e18cdf3a6ded8985ad3d
FROM ${NODE_IMAGE}

RUN addgroup -S -g 1001 factory-edge && adduser -S -D -H -u 1001 -G factory-edge factory-edge
WORKDIR /app
COPY --chown=factory-edge:factory-edge package.json server.mjs start.mjs ./
USER factory-edge
EXPOSE 7462
CMD ["node", "start.mjs"]
