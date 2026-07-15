from __future__ import annotations

import hmac
import json
import os
import signal
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

from mail_intake import (
    MAX_RAW_BYTES,
    GmailAdapter,
    IntakeError,
    MailStore,
    authenticated_actor_principal,
    gmail_config_from_env,
    imap_config_from_env,
    masked_mailbox,
    sync_imap_once,
    sync_provider_once,
)

READINESS_DIAGNOSTICS = frozenset(
    {
        "evidence_not_ready",
        "operation_in_progress",
        "orphan_pressure",
        "readiness_error",
        "sync_in_progress",
    }
)


def _required_env(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


class IntakeRuntime:
    def __init__(self) -> None:
        self.token = _required_env("FACTORY_MAIL_INTERNAL_TOKEN")
        self.indexer_token = _required_env("FACTORY_INDEXER_TOKEN")
        self.store = MailStore(os.environ.get("FACTORY_MAIL_DATA_DIR", "/data"))
        self.imap = imap_config_from_env()
        gmail_config = gmail_config_from_env()
        self.gmail = GmailAdapter(gmail_config) if gmail_config is not None else None
        self._operation_condition = threading.Condition()
        self._operation_mode = "idle"
        self.stop_event = threading.Event()
        try:
            self.sync_interval = int(os.environ.get("FACTORY_MAIL_SYNC_INTERVAL", "300"))
        except ValueError as error:
            raise RuntimeError("FACTORY_MAIL_SYNC_INTERVAL must be an integer") from error
        if not 30 <= self.sync_interval <= 86400:
            raise RuntimeError("FACTORY_MAIL_SYNC_INTERVAL must be between 30 and 86400 seconds")

    def close(self) -> None:
        self.stop_event.set()
        self.store.close()

    @contextmanager
    def _exclusive_operation(self, mode: str) -> Iterator[None]:
        with self._operation_condition:
            while self._operation_mode == "readiness":
                self._operation_condition.wait()
            if self._operation_mode != "idle":
                raise IntakeError("mail synchronization is already running")
            self._operation_mode = mode
        try:
            yield
        finally:
            with self._operation_condition:
                self._operation_mode = "idle"
                self._operation_condition.notify_all()

    def sync(self) -> dict[str, object]:
        if self.imap is None and self.gmail is None:
            raise IntakeError("No mailbox provider is configured; import an RFC822 .eml file instead")
        with self._exclusive_operation("sync"):
            with self.store.sync_gate.exclusive() as acquired:
                if not acquired:
                    raise IntakeError(
                        "mail synchronization is already running in another process"
                    )
                results: list[dict[str, object]] = []
                if self.gmail is not None:
                    results.append(sync_provider_once(self.store, self.gmail))
                if self.imap is not None:
                    results.append(sync_imap_once(self.store, self.imap))
                return {"providers": results}

    def background_loop(self) -> None:
        if self.imap is None and self.gmail is None:
            return
        while not self.stop_event.is_set():
            try:
                self.sync()
            except Exception as error:
                print(f"[factory-mail] sync failed: {str(error)[:300]}", flush=True)
            if self.stop_event.wait(self.sync_interval):
                return

    def public_status(self) -> dict[str, object]:
        status = self.store.status()
        return {
            **status,
            "imapConfigured": self.imap is not None,
            "gmailConfigured": self.gmail is not None,
            "providerConfigured": self.imap is not None or self.gmail is not None,
            "mailbox": (
                masked_mailbox(self.gmail.mailbox_label)
                if self.gmail
                else masked_mailbox(self.imap.username) if self.imap else None
            ),
            "syncInProgress": self.store.sync_gate.sync_in_progress(),
        }

    def _evidence_ready(self) -> bool:
        orphan_status = self.store.evidence_orphan_status()
        return bool(orphan_status["ready"]) and self.store.configured_evidence_ready(
            gmail_account_id=self.gmail.account_id if self.gmail is not None else None,
            imap_mailbox_id=self.imap.mailbox_id if self.imap is not None else None,
        )

    def _evidence_diagnostic(self) -> str:
        if not bool(self.store.evidence_orphan_status()["ready"]):
            return "orphan_pressure"
        return "evidence_not_ready"

    @contextmanager
    def readiness_snapshot(self) -> Iterator[tuple[bool, str | None]]:
        with self._operation_condition:
            while self._operation_mode == "readiness":
                self._operation_condition.wait()
            available = self._operation_mode == "idle"
            if available:
                self._operation_mode = "readiness"
        if not available:
            yield False, "operation_in_progress"
            return
        try:
            with self.store.sync_gate.snapshot() as acquired:
                if not acquired:
                    yield False, "sync_in_progress"
                else:
                    ready = bool(self._evidence_ready())
                    yield ready, None if ready else self._evidence_diagnostic()
        finally:
            with self._operation_condition:
                self._operation_mode = "idle"
                self._operation_condition.notify_all()

    def ready(self) -> bool:
        with self.readiness_snapshot() as (ready, _diagnostic):
            return ready

    def recover(self, payload: dict[str, object], *, actor: str) -> dict[str, object]:
        with self._exclusive_operation("recovery"):
            with self.store.sync_gate.exclusive() as acquired:
                if not acquired:
                    raise IntakeError(
                        "mail synchronization is already running in another process"
                    )
                provider = payload.get("provider")
                if provider == "gmail":
                    if set(payload) != {"provider"}:
                        raise IntakeError("Gmail recovery accepts only provider")
                    if self.gmail is None:
                        raise IntakeError("Gmail is not configured")
                    self.store.reset_terminal_gmail_frontier(
                        self.gmail.account_id, actor=actor
                    )
                    return {"provider": "gmail", "accepted": True}
                if provider == "imap":
                    if set(payload) != {"provider", "uidValidity", "uids"}:
                        raise IntakeError(
                            "IMAP recovery requires provider, uidValidity, and uids"
                        )
                    if self.imap is None:
                        raise IntakeError("IMAP is not configured")
                    requeued = self.store.requeue_quarantined_imap_uids(
                        self.imap.mailbox_id,
                        uid_validity=payload["uidValidity"],
                        uids=payload["uids"],
                        actor=actor,
                    )
                    return {
                        "provider": "imap",
                        "accepted": True,
                        "requeued": requeued,
                    }
                raise IntakeError("recovery provider must be gmail or imap")


RUNTIME: IntakeRuntime | None = None


class IntakeHandler(BaseHTTPRequestHandler):
    server_version = "SHINRAIFactoryMail/1"

    def log_message(self, message: str, *args: object) -> None:
        print(f"[factory-mail] {self.address_string()} {message % args}", flush=True)

    @property
    def runtime(self) -> IntakeRuntime:
        assert RUNTIME is not None
        return RUNTIME

    def _authenticate(self) -> bool:
        supplied = self.headers.get("Authorization", "")
        expected = f"Bearer {self.runtime.token}"
        if not hmac.compare_digest(supplied.encode(), expected.encode()):
            self._json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
            return False
        return True

    def _authenticate_indexer(self) -> bool:
        supplied = self.headers.get("Authorization", "")
        expected = f"Bearer {self.runtime.indexer_token}"
        if not hmac.compare_digest(supplied.encode(), expected.encode()):
            self._json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
            return False
        return True

    def _headers(self, status: int, content_type: str, length: int) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

    def _json(self, status: int, payload: object) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(body))
        self.wfile.write(body)

    @staticmethod
    def _ready_payload(ready: bool, diagnostic: str | None = None) -> dict[str, object]:
        if ready:
            return {"ready": True}
        reason = diagnostic if diagnostic in READINESS_DIAGNOSTICS else "readiness_error"
        return {"ready": False, "reason": reason}

    def _binary(self, content: bytes, content_type: str, filename: str) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(filename)}")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def _read_body(self, limit: int) -> bytes:
        if self.headers.get("Transfer-Encoding"):
            raise IntakeError("chunked request bodies are not accepted")
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise IntakeError("Content-Length is required")
        try:
            length = int(raw_length)
        except ValueError as error:
            raise IntakeError("invalid Content-Length") from error
        if length < 1 or length > limit:
            raise IntakeError(f"request body must be between 1 and {limit} bytes")
        body = self.rfile.read(length)
        if len(body) != length:
            raise IntakeError("request body ended early")
        return body

    def _path_parts(self) -> list[str]:
        return [unquote(part) for part in urlparse(self.path).path.split("/") if part]

    def _authenticated_actor(self) -> str:
        return authenticated_actor_principal(
            self.headers.get("X-Shinrai-Actor-Principal", "")
        )

    def do_GET(self) -> None:
        try:
            parts = self._path_parts()
            if parts == ["health"]:
                self._json(HTTPStatus.OK, {"ok": True})
                return
            if parts == ["ready"]:
                try:
                    with self.runtime.readiness_snapshot() as (ready, diagnostic):
                        self._json(
                            HTTPStatus.OK if ready else HTTPStatus.SERVICE_UNAVAILABLE,
                            self._ready_payload(ready, diagnostic),
                        )
                except Exception as error:
                    print(f"[factory-mail] readiness failure: {error}", flush=True)
                    self._json(
                        HTTPStatus.SERVICE_UNAVAILABLE,
                        self._ready_payload(False),
                    )
                return
            if not self._authenticate():
                return
            if parts == ["v1", "status"]:
                self._json(HTTPStatus.OK, self.runtime.public_status())
                return
            if parts == ["v1", "messages"]:
                query = parse_qs(urlparse(self.path).query)
                try:
                    limit = int(query.get("limit", ["100"])[0])
                except ValueError as error:
                    raise IntakeError("limit must be an integer") from error
                self._json(HTTPStatus.OK, {"messages": self.runtime.store.list_messages(limit)})
                return
            if parts == ["v1", "catalog"]:
                self._json(HTTPStatus.OK, {"clients": self.runtime.store.list_catalog()})
                return
            if (
                len(parts) == 4
                and parts[:2] == ["v1", "messages"]
                and parts[3] == "routing"
            ):
                self._json(
                    HTTPStatus.OK,
                    self.runtime.store.routing_context(parts[2]),
                )
                return
            if (
                len(parts) == 4
                and parts[:2] == ["v1", "messages"]
                and parts[3] == "routing-audit"
            ):
                self._json(
                    HTTPStatus.OK,
                    self.runtime.store.routing_audit(parts[2]),
                )
                return
            if len(parts) == 3 and parts[:2] == ["v1", "messages"]:
                message = self.runtime.store.get_message(parts[2])
                if message is None:
                    self._json(HTTPStatus.NOT_FOUND, {"error": "message not found"})
                else:
                    self._json(HTTPStatus.OK, {"message": message})
                return
            if len(parts) == 4 and parts[:2] == ["v1", "messages"] and parts[3] == "raw":
                self._binary(
                    self.runtime.store.read_raw(parts[2]),
                    "message/rfc822",
                    f"{parts[2]}.eml",
                )
                return
            if (
                len(parts) == 5
                and parts[:2] == ["v1", "messages"]
                and parts[3] == "attachments"
            ):
                metadata, content = self.runtime.store.read_attachment(parts[2], parts[4])
                self._binary(content, str(metadata["mimeType"]), str(metadata["name"]))
                return
            self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
        except KeyError:
            self._json(HTTPStatus.NOT_FOUND, {"error": "evidence not found"})
        except IntakeError as error:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        except Exception as error:
            print(f"[factory-mail] GET failure: {error}", flush=True)
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "internal error"})

    def do_POST(self) -> None:
        try:
            parts = self._path_parts()
            # The evidence worker is a separate Factory service, not a human
            # operator.  It uses the same private daemon credential but cannot
            # invoke any operator mutation route and cannot alter queue evidence.
            if parts[:2] == ["v1", "index"]:
                if not self._authenticate_indexer():
                    return
            elif not self._authenticate():
                return
            if parts == ["v1", "index", "claim"]:
                job = self.runtime.store.claim_evidence_index_job()
                self._json(HTTPStatus.OK, {"job": job})
                return
            if len(parts) == 4 and parts[:2] == ["v1", "index"] and parts[3] in {"complete", "failed"}:
                if self.headers.get_content_type() != "application/json":
                    raise IntakeError("index result requires application/json content")
                payload = json.loads(self._read_body(4_096))
                if not isinstance(payload, dict):
                    raise IntakeError("index result must be an object")
                if parts[3] == "complete":
                    if set(payload) != {"sourceSha256"}:
                        raise IntakeError("index completion accepts only sourceSha256")
                    self.runtime.store.complete_evidence_index_job(parts[2], payload["sourceSha256"])
                    self._json(HTTPStatus.OK, {"ok": True})
                else:
                    if set(payload) != {"sourceSha256", "reason"}:
                        raise IntakeError("index failure accepts only sourceSha256 and reason")
                    self.runtime.store.fail_evidence_index_job(parts[2], payload["sourceSha256"], payload["reason"])
                    self._json(HTTPStatus.OK, {"ok": True})
                return
            if (
                len(parts) == 4
                and parts[:2] == ["v1", "messages"]
                and parts[3] == "promoted"
            ):
                self._json(
                    HTTPStatus.GONE,
                    {
                        "error": (
                            "legacy direct promotion is gone; "
                            "use confirmed routing promotion"
                        )
                    },
                )
                return
            try:
                actor = self._authenticated_actor()
            except IntakeError as error:
                self._json(HTTPStatus.FORBIDDEN, {"error": str(error)})
                return
            if parts == ["v1", "import"]:
                if self.headers.get_content_type() not in {"message/rfc822", "application/octet-stream"}:
                    raise IntakeError("import requires message/rfc822 content")
                raw = self._read_body(MAX_RAW_BYTES)
                message = self.runtime.store.ingest(
                    raw,
                    source="import",
                    mailbox_id="manual-import",
                )
                self._json(HTTPStatus.OK, {"message": message})
                return
            if parts == ["v1", "sync"]:
                result = self.runtime.sync()
                self._json(HTTPStatus.OK, {"result": result})
                return
            if parts == ["v1", "recovery"]:
                if self.headers.get_content_type() != "application/json":
                    raise IntakeError("recovery requires application/json content")
                payload = json.loads(self._read_body(16_384))
                if not isinstance(payload, dict):
                    raise IntakeError("recovery payload must be an object")
                result = self.runtime.recover(payload, actor=actor)
                self._json(HTTPStatus.OK, {"recovery": result})
                return
            if parts == ["v1", "catalog", "clients"]:
                payload = json.loads(self._read_body(32_768))
                if not isinstance(payload, dict):
                    raise IntakeError("client payload must be an object")
                client = self.runtime.store.create_client(
                    payload.get("displayName"),
                    legal_name=payload.get("legalName"),
                    identities=payload.get("identities"),
                    actor=actor,
                )
                self._json(HTTPStatus.CREATED, {"client": client})
                return
            if (
                len(parts) == 5
                and parts[:3] == ["v1", "catalog", "clients"]
                and parts[4] == "projects"
            ):
                payload = json.loads(self._read_body(32_768))
                if not isinstance(payload, dict):
                    raise IntakeError("project payload must be an object")
                project = self.runtime.store.create_project(
                    parts[3],
                    payload.get("name"),
                    code=payload.get("code"),
                    aliases=payload.get("aliases"),
                    actor=actor,
                )
                self._json(HTTPStatus.CREATED, {"project": project})
                return
            if (
                len(parts) == 4
                and parts[:2] == ["v1", "messages"]
                and parts[3] == "assignment"
            ):
                payload = json.loads(self._read_body(16_384))
                if not isinstance(payload, dict):
                    raise IntakeError("assignment payload must be an object")
                case = self.runtime.store.assign_case(
                    parts[2],
                    client_id=payload.get("clientId"),
                    project_id=payload.get("projectId"),
                    expected_version=payload.get("expectedVersion"),
                    route_hash=payload.get("routeHash"),
                    candidate_snapshot_sha256=payload.get("candidateSnapshotSha256"),
                    actor=actor,
                )
                self._json(HTTPStatus.OK, {"case": case})
                return
            if (
                len(parts) == 4
                and parts[:2] == ["v1", "messages"]
                and parts[3] == "promotion"
            ):
                payload = json.loads(self._read_body(8_192))
                if not isinstance(payload, dict):
                    raise IntakeError("promotion payload must be an object")
                result = self.runtime.store.promote_case(
                    parts[2],
                    expected_version=payload.get("expectedVersion"),
                    routing_confirmation_id=payload.get("routingConfirmationId"),
                    routing_snapshot_sha256=payload.get("routingSnapshotSha256"),
                    actor=actor,
                )
                self._json(HTTPStatus.OK, result)
                return
            self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
        except KeyError:
            self._json(HTTPStatus.NOT_FOUND, {"error": "message not found"})
        except (IntakeError, json.JSONDecodeError) as error:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        except Exception as error:
            print(f"[factory-mail] POST failure: {error}", flush=True)
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "internal error"})


def main() -> None:
    global RUNTIME
    RUNTIME = IntakeRuntime()
    host = os.environ.get("FACTORY_MAIL_BIND_HOST", "0.0.0.0")
    port = int(os.environ.get("FACTORY_MAIL_PORT", "7460"))
    server = ThreadingHTTPServer((host, port), IntakeHandler)
    server.daemon_threads = True

    def stop(_signum: int, _frame: object) -> None:
        RUNTIME.stop_event.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    sync_thread = threading.Thread(target=RUNTIME.background_loop, name="imap-sync", daemon=True)
    sync_thread.start()
    print(f"[factory-mail] listening on {host}:{port}", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        RUNTIME.stop_event.set()
        sync_thread.join(timeout=5)
        server.server_close()
        RUNTIME.close()


if __name__ == "__main__":
    main()
