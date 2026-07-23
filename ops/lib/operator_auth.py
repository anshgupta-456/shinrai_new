"""Protected operator authentication inputs for live WS verification scripts."""

from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable


class OperatorAuthError(RuntimeError):
    """Raised when operator credentials or login responses violate the contract."""


@dataclass(frozen=True)
class OperatorSession:
    token: str
    tenant_id: str
    product: str
    principal_id: str | None = None
    operator_email: str | None = None


HttpClient = Callable[..., tuple[int, Any]]


def _validate_trusted_parents(path: Path, label: str) -> None:
    current = path.parent
    while True:
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise OperatorAuthError(f"{label} parent must be a real directory: {current}")
        if info.st_uid not in (os.getuid(), 0):
            raise OperatorAuthError(f"{label} parent has an untrusted owner: {current}")
        if stat.S_IMODE(info.st_mode) & 0o022:
            raise OperatorAuthError(f"{label} parent is group/other writable: {current}")
        if current == current.parent:
            return
        current = current.parent


def read_private_file(path_value: str, label: str, min_size: int, max_size: int) -> bytes:
    path = Path(path_value).expanduser()
    if not path.is_absolute():
        raise OperatorAuthError(f"{label} path must be absolute")
    try:
        info = path.lstat()
    except FileNotFoundError as exc:
        raise OperatorAuthError(f"{label} is missing: {path}") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise OperatorAuthError(f"{label} must be a regular non-symlink file")
    if info.st_uid != os.getuid():
        raise OperatorAuthError(f"{label} must be owned by the current operator")
    if stat.S_IMODE(info.st_mode) != 0o600:
        raise OperatorAuthError(f"{label} mode must be exactly 0600")
    if not min_size <= info.st_size <= max_size:
        raise OperatorAuthError(f"{label} size must be between {min_size} and {max_size} bytes")
    _validate_trusted_parents(path, label)
    return path.read_bytes()


def read_operator_password(path_value: str) -> str:
    raw = read_private_file(path_value, "operator password file", 32, 256)
    try:
        password = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise OperatorAuthError("operator password file must be UTF-8") from exc
    if any(char.isspace() or not char.isprintable() for char in password):
        raise OperatorAuthError("operator password file must contain one printable record without whitespace")
    return password


def _session_from_mapping(product: str, value: Any, *, require_principal: bool = False) -> OperatorSession:
    if not isinstance(value, dict):
        raise OperatorAuthError(f"operator token file entry for {product} must be an object")
    token = value.get("token")
    tenant_id = value.get("tenantId")
    response_product = value.get("product")
    principal_id = value.get("principalId")
    operator_email = value.get("operatorEmail")
    if not isinstance(token, str) or not 16 <= len(token) <= 16384:
        raise OperatorAuthError(f"operator token file entry for {product} has an invalid token")
    if not isinstance(tenant_id, str) or not 1 <= len(tenant_id) <= 256:
        raise OperatorAuthError(f"operator token file entry for {product} has an invalid tenantId")
    if response_product != product:
        raise OperatorAuthError(f"operator token file entry for {product} has the wrong product")
    if require_principal:
        if not isinstance(principal_id, str) or not 1 <= len(principal_id) <= 256:
            raise OperatorAuthError(f"operator token file entry for {product} has an invalid principalId")
        if (
            not isinstance(operator_email, str)
            or not 3 <= len(operator_email) <= 254
            or "@" not in operator_email
            or any(char.isspace() for char in operator_email)
            or operator_email != operator_email.lower()
        ):
            raise OperatorAuthError(f"operator token file entry for {product} has an invalid operatorEmail")
    return OperatorSession(
        token=token,
        tenant_id=tenant_id,
        product=product,
        principal_id=principal_id if isinstance(principal_id, str) else None,
        operator_email=operator_email if isinstance(operator_email, str) else None,
    )


def read_operator_token_file(path_value: str, products: Iterable[str]) -> dict[str, OperatorSession]:
    raw = read_private_file(path_value, "operator token file", 16, 65536)
    try:
        payload = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OperatorAuthError("operator token file must contain valid UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise OperatorAuthError("operator token file must contain a JSON object")
    return {
        product: _session_from_mapping(product, payload.get(product), require_principal=True)
        for product in products
    }


def load_operator_sessions(
    http: HttpClient,
    be_url: str,
    products: Iterable[str],
    *,
    email: str | None,
    password_file: str | None,
    token_file: str | None,
) -> dict[str, OperatorSession]:
    requested_products = tuple(products)
    if token_file:
        if email or password_file:
            raise OperatorAuthError("use either --operator-token-file or email plus password file, not both")
        declared = read_operator_token_file(token_file, requested_products)
        verified: dict[str, OperatorSession] = {}
        verified_principal: tuple[str, str] | None = None
        for product, candidate in declared.items():
            status, body = http(
                "GET",
                f"{be_url.rstrip('/')}/auth/session",
                headers={
                    "Authorization": f"Bearer {candidate.token}",
                    "X-Shinrai-Product": product,
                },
            )
            if status != 200 or not isinstance(body, dict):
                raise OperatorAuthError(f"operator token verification failed for {product}: HTTP {status}")
            server_tenant = body.get("tenantId")
            server_product = body.get("product")
            server_principal = body.get("principalId")
            server_email = body.get("operatorEmail")
            if not isinstance(server_tenant, str) or not 1 <= len(server_tenant) <= 256:
                raise OperatorAuthError(f"Core returned an invalid tenant binding for {product}")
            if server_product != product:
                raise OperatorAuthError(f"Core returned the wrong product binding for {product}")
            if not isinstance(server_principal, str) or not 1 <= len(server_principal) <= 256:
                raise OperatorAuthError(f"Core returned an invalid operator principal for {product}")
            if (
                not isinstance(server_email, str)
                or not 3 <= len(server_email) <= 254
                or "@" not in server_email
                or server_email != server_email.lower()
            ):
                raise OperatorAuthError(f"Core returned an invalid operator email for {product}")
            if (
                candidate.tenant_id != server_tenant
                or candidate.product != server_product
                or candidate.principal_id != server_principal
                or candidate.operator_email != server_email
            ):
                raise OperatorAuthError(f"operator token file binding does not match Core for {product}")
            principal = (server_principal, server_email)
            if verified_principal is not None and principal != verified_principal:
                raise OperatorAuthError("operator token file products do not belong to one principal")
            verified_principal = principal
            verified[product] = OperatorSession(
                token=candidate.token,
                tenant_id=server_tenant,
                product=server_product,
                principal_id=server_principal,
                operator_email=server_email,
            )
        return verified
    if not email or not password_file:
        raise OperatorAuthError(
            "live verification requires --operator-email with --operator-password-file, "
            "or --operator-token-file"
        )
    if any(char.isspace() for char in email) or "@" not in email:
        raise OperatorAuthError("operator email is invalid")

    password = read_operator_password(password_file)
    sessions: dict[str, OperatorSession] = {}
    for product in requested_products:
        status, body = http(
            "POST",
            f"{be_url.rstrip('/')}/auth/login",
            {"email": email, "password": password, "product": product},
        )
        if status != 200 or not isinstance(body, dict):
            raise OperatorAuthError(f"operator login failed for {product}: HTTP {status}")
        sessions[product] = _session_from_mapping(product, body)
    return sessions
