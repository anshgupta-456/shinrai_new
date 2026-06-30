"use client";

import { Tooltip as AstryxTooltip } from "@astryxdesign/core/Tooltip";
import type { TooltipProps } from "@astryxdesign/core/Tooltip";

export type { TooltipProps };

/** SHINRAI tooltip — Astryx Tooltip wrapper. */
export function Tooltip(props: TooltipProps) {
    return <AstryxTooltip {...props} />;
}
