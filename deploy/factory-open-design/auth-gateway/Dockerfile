FROM python:3.12-alpine

RUN addgroup -S -g 1001 factory-auth && adduser -S -D -H -u 1001 -G factory-auth factory-auth
WORKDIR /app
COPY --chown=factory-auth:factory-auth server.py /app/server.py
USER factory-auth
EXPOSE 7461
CMD ["python3", "-B", "/app/server.py"]
