FROM python:3.12-alpine

RUN addgroup -S -g 1002 factory-index && adduser -S -D -H -u 1002 -G factory-index factory-index
WORKDIR /app
COPY --chown=factory-index:factory-index indexer.py /app/indexer.py
USER factory-index
CMD ["python3", "-B", "/app/indexer.py"]
