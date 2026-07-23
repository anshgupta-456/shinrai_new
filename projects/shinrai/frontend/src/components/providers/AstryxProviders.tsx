"use client";

import Link from "next/link";
import { Theme } from "@astryxdesign/core/theme";
import { LinkProvider } from "@astryxdesign/core/Link";
import { shinraiTheme } from "@/theme/shinrai";

/** Wraps the app with Astryx Theme + Next.js Link for router-aware buttons. */
export function AstryxProviders({ children }: { children: React.ReactNode }) {
    return (
        <div
            data-astryx-theme="shinrai"
            data-astryx-media="light"
            className="min-h-dvh text-[var(--fg)]"
        >
            <Theme theme={shinraiTheme}>
                <LinkProvider component={Link}>{children}</LinkProvider>
            </Theme>
        </div>
    );
}
