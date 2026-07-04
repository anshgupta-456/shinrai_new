import jwt from "jsonwebtoken";
import { NextResponse } from "next/server";

/** On-prem demo login — mints an HS256 JWT matching BE requireAuth. Gated by SHINRAI_ALLOW_DEV_LOGIN. */
export async function POST(req: Request) {
    if (process.env.SHINRAI_ALLOW_DEV_LOGIN !== "1") {
        return new NextResponse("forbidden", { status: 403 });
    }
    const secret = process.env.SUPABASE_JWT_SECRET;
    if (!secret) {
        return new NextResponse("SUPABASE_JWT_SECRET not configured", { status: 503 });
    }
    const body = (await req.json()) as { tenantId?: string; product?: string };
    const tenantId = body.tenantId?.trim();
    if (!tenantId) {
        return new NextResponse("tenantId required", { status: 400 });
    }
    const DEV_TENANTS: ReadonlySet<string> = new Set([
        "tenant-corp-0001",
        "tenant-edu-0001",
        "tenant-factory-0001",
    ]);
    if (!DEV_TENANTS.has(tenantId)) {
        return new NextResponse("forbidden", { status: 403 });
    }
    // Mint a rich token (tid present) so the new requireAuth + tenantOf/principalOf treat it cleanly.
    // Legacy consumers that only looked at sub still see the tenant id (compat).
    const token = jwt.sign({ sub: tenantId, tid: tenantId, prd: body.product ?? "corporate", role: "authenticated" }, secret, {
        algorithm: "HS256",
        expiresIn: "12h",
    });
    return NextResponse.json({ token, product: body.product ?? "corporate", tenantId });
}
