"use client";

import { Badge as AstryxBadge } from "@astryxdesign/core/Badge";
import type { BadgeProps as AstryxBadgeProps } from "@astryxdesign/core/Badge";

export type BadgeProps = AstryxBadgeProps;

/** SHINRAI badge — Astryx Badge with shinrai-badge class. */
export function Badge({ className, ...props }: BadgeProps) {
    return (
        <AstryxBadge
            className={["shinrai-badge", className].filter(Boolean).join(" ")}
            {...props}
        />
    );
}
