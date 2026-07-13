import jwt from "jsonwebtoken";
import { NextResponse } from "next/server";
import { devOpsClaims, isCoreProduct } from "../../../lib/devAuth";

/** Operator-only dev escape hatch. It cannot mint a password-auth user session. */
export async function POST(req: Request) {
    if (process.env.SHINRAI_ALLOW_DEV_LOGIN !== "1") {
        return new NextResponse("forbidden", { status: 403 });
    }
    const secret = process.env.SUPABASE_JWT_SECRET;
    if (!secret || secret.length < 32) {
        return new NextResponse("SUPABASE_JWT_SECRET not configured", { status: 503 });
    }
    const body = (await req.json()) as { tenantId?: string; product?: string };
    const tenantId = body.tenantId?.trim();
    const product = body.product ?? "corporate";
    if (!tenantId) {
        return new NextResponse("tenantId required", { status: 400 });
    }
    if (!isCoreProduct(product)) {
        return new NextResponse("forbidden", { status: 403 });
    }
    const claims = devOpsClaims(tenantId, product);
    if (!claims) {
        return new NextResponse("forbidden", { status: 403 });
    }
    // Exact sub+scope shape: no tid/prd/email/version claims, so it cannot be
    // interpreted as the retired public password login or refreshed via switch.
    const token = jwt.sign(claims, secret, {
        algorithm: "HS256",
        expiresIn: "12h",
    });
    return NextResponse.json({ token, product, tenantId });
}
