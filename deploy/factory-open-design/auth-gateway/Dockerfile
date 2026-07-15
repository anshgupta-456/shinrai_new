FROM python:3.12-alpine

RUN apk add --no-cache su-exec && \
    addgroup -S -g 1001 factory-auth && adduser -S -D -H -u 1001 -G factory-auth factory-auth
WORKDIR /app
COPY --chown=factory-auth:factory-auth server.py /app/server.py
COPY entrypoint.sh /entrypoint.sh
RUN chmod 0555 /entrypoint.sh
EXPOSE 7461
ENTRYPOINT ["/entrypoint.sh"]
CMD ["python3", "-B", "/app/server.py"]
