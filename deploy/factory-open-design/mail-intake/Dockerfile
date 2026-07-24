FROM python:3.13-alpine

RUN addgroup -S -g 1001 shinrai \
    && adduser -S -D -H -u 1001 -G shinrai shinrai \
    && mkdir -p /data \
    && chown shinrai:shinrai /data

WORKDIR /app
COPY mail_intake.py server.py orphan_maintenance.py ./
RUN python -B -c "import mail_intake, orphan_maintenance, server"

USER shinrai
EXPOSE 7460
CMD ["python", "-B", "server.py"]
