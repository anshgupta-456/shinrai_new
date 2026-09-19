"use client";

import { useApp } from "@/lib/app-context";
import { switchProduct } from "@/lib/coreClient";
import { productPath, redirectProductForPath, pathSegment, slugToProduct, pinnedShellRedirect } from "@/lib/product-routes";
import { useParams, usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

/** URL is the product SKU boundary: `/corporate/*` vs `/education/*` vs `/factory/*`. */
export default function ProductLayout({ children }: { children: React.ReactNode }) {
    const params = useParams();
    const pathname = usePathname();
    const router = useRouter();
    const { session, setSession, skuPin } = useApp();
    const urlProduct = slugToProduct(String(params.product ?? ""));
    const pinnedBounce = pinnedShellRedirect(urlProduct, pathname, skuPin);
    const foreignProduct =
        skuPin === null && urlProduct ? redirectProductForPath(urlProduct, pathname) : null;
    const sessionMismatch =
        !!session &&
        !!urlProduct &&
        (session.product !== urlProduct || jwtProduct(session.token) !== urlProduct);

    useEffect(() => {
        let cancelled = false;
        if (pinnedBounce) {
            router.replace(productPath(pinnedBounce.product, pinnedBounce.segment));
            return () => {
                cancelled = true;
            };
        }
        if (!urlProduct) {
            router.replace(productPath("corporate", "home"));
            return () => {
                cancelled = true;
            };
        }
        if (foreignProduct) {
            const seg = pathSegment(pathname) ?? "home";
            router.replace(productPath(foreignProduct, seg));
            return () => {
                cancelled = true;
            };
        }
        if (session && (session.product !== urlProduct || jwtProduct(session.token) !== urlProduct)) {
            void switchProduct(session.token, urlProduct)
                .then((next) => {
                    if (cancelled) return;
                    setSession({
                        ...session,
                        token: next.token,
                        tenantId: next.tenantId,
                        product: next.product,
                    });
                })
                .catch(() => {
                    if (!cancelled) setSession(null);
                });
        }
        return () => {
            cancelled = true;
        };
    }, [urlProduct, pathname, foreignProduct, pinnedBounce, session, setSession, router]);

    if (pinnedBounce) {
        return (
            <div className="flex h-full min-h-0 flex-1 items-center justify-center text-sm text-[var(--color-muted)]">
                SHINRAI
            </div>
        );
    }
    if (!urlProduct) return null;
    if (foreignProduct || sessionMismatch) {
        return (
            <div className="flex h-full min-h-0 flex-1 items-center justify-center text-sm text-[var(--color-muted)]">
                SHINRAI
            </div>
        );
    }
    return children;
}

function jwtProduct(token: string): string | null {
    try {
        const [, payload] = token.split(".");
        if (!payload) return null;
        const json = JSON.parse(atob(payload.replace(/-/g, "+").replace(/_/g, "/"))) as { prd?: unknown };
        return typeof json.prd === "string" ? json.prd : null;
    } catch {
        return null;
    }
}
