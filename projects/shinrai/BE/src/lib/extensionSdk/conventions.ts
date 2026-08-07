/**
 * Phase 7 — Error model + pagination + streaming conventions (spec as code).
 */

export const ERROR_MODEL = {
    shape: {
        error: "string machine code",
        message: "optional human string",
        details: "optional object",
    },
    codes: [
        "unauthorized",
        "forbidden",
        "not_found",
        "bad_request",
        "invalid_request",
        "conflict",
        "brain_unavailable",
        "internal_error",
        "flag_disabled",
    ],
    http_map: {
        "400": "bad_request / invalid_request",
        "401": "unauthorized",
        "403": "forbidden",
        "404": "not_found / flag off",
        "409": "conflict (recipe recovery / CAS)",
        "422": "moat precondition",
        "502": "upstream (brain/spark)",
        "503": "unavailable / misconfigured",
    },
} as const;

export const PAGINATION = {
    style: "limit + cursor_or_after_seq",
    conventions: [
        "List endpoints accept limit (clamped server-side)",
        "WR SSE uses after_seq for resume",
        "No unbounded list without limit",
    ],
} as const;

export const STREAMING = {
    chat_sse: "GET /agent/chats/:chat_id/runs/:run_id/events",
    workspace_sse: "GET /agent/workspace/:id/events?after_seq=",
    content_type: "text/event-stream",
    frame_validation: "assertShinraiEvent fail-closed before emit",
} as const;

export const AUTH_MODEL = {
    jwt: "HS256 via SUPABASE_JWT_SECRET; claims tid + product membership",
    product_header: "X-Shinrai-Product: corporate | education | factory",
    never_from_body: ["tenant_id", "product"],
    cors: "FE origin allow-list; Authorization + X-Shinrai-Product",
} as const;
