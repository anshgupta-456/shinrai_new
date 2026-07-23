import { NextResponse } from "next/server";

const COOKIE_NAME = "__Secure-shinrai-factory-session";
const MAX_TOKEN_LENGTH = 8192;

function bearerToken(request: Request): string | null {
    const authorization = request.headers.get("authorization") || "";
    if (!authorization.startsWith("Bearer ")) return null;
    const token = authorization.slice("Bearer ".length).trim();
    return token.length > 0 && token.length <= MAX_TOKEN_LENGTH ? token : null;
}

export async function POST(request: Request) {
    const token = bearerToken(request);
    if (!token) {
        return NextResponse.json({ error: "unauthorized" }, { status: 401 });
    }

    const coreBase = process.env.CORE_API_PROXY_TARGET || "http://127.0.0.1:3001";
    let validation: Response;
    try {
        validation = await fetch(`${coreBase}/auth/factory/session`, {
            headers: { Authorization: `Bearer ${token}` },
            cache: "no-store",
            signal: AbortSignal.timeout(5_000),
        });
    } catch {
        return NextResponse.json({ error: "factory_session_unavailable" }, { status: 503 });
    }
    if (!validation.ok) {
        return NextResponse.json({ error: "unauthorized" }, { status: 401 });
    }

    const response = NextResponse.json({ ok: true });
    response.cookies.set({
        name: COOKIE_NAME,
        value: token,
        httpOnly: true,
        sameSite: "lax",
        // Cloudflare terminates TLS before the internal Core FE hop, so the
        // request URL is not a trustworthy indicator of the public scheme.
        secure: process.env.NODE_ENV === "production",
        // Open Design's pinned client uses root-relative daemon, artifact,
        // and frame URLs. Core routes those requests to the isolated Factory
        // proxy only when this dedicated cookie is present.
        path: "/",
    });
    response.headers.set("Cache-Control", "no-store");
    return response;
}
