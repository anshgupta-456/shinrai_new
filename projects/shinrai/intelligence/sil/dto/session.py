"""Session / auth context DTO passed from L0 (Core). Analyzer does not re-auth."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Product = Literal["corporate", "education", "factory"]


@dataclass(frozen=True, slots=True)
class SessionContext:
    """Trusted session context supplied by Core after auth + product-scope.

    Fields (implementation spec §P4-M1 Required DTOs):
      tenant_id, product, user_id, auth scopes.
    """

    tenant_id: str
    product: Product
    user_id: str
    auth_scopes: tuple[str, ...]
