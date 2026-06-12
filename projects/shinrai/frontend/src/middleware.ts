import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

/** Legacy flat routes → product-scoped URLs (Corporate default for corp pages). */
const LEGACY_CORP: Record<string, string> = {
    "/assistant": "/corporate/assistant",
    "/email": "/corporate/email",
    "/calendar": "/corporate/calendar",
    "/meetings": "/corporate/meetings",
    "/files": "/corporate/files",
    "/brain": "/corporate/brain",
    "/approvals": "/corporate/approvals",
    "/settings": "/corporate/settings",
};

export function middleware(request: NextRequest) {
    const { pathname, search } = request.nextUrl;

    if (pathname === "/") {
        return NextResponse.redirect(new URL("/corporate/assistant", request.url));
    }

    const legacy = LEGACY_CORP[pathname];
    if (legacy) {
        return NextResponse.redirect(new URL(`${legacy}${search}`, request.url));
    }

    return NextResponse.next();
}

export const config = {
    matcher: [
        "/",
        "/assistant",
        "/email",
        "/calendar",
        "/meetings",
        "/files",
        "/brain",
        "/approvals",
        "/settings",
    ],
};
