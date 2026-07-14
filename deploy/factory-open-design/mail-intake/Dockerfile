FROM python:3.13-alpine

RUN addgroup -S shinrai \
    && adduser -S -G shinrai -h /app shinrai \
    && mkdir -p /data \
    && chown shinrai:shinrai /data

WORKDIR /app
COPY mail_intake.py server.py orphan_maintenance.py ./
RUN python -B -c "import mail_intake, orphan_maintenance, server"

USER shinrai
EXPOSE 7460
CMD ["python", "-B", "server.py"]
