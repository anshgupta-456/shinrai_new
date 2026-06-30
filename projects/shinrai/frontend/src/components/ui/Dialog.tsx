"use client";

import { Dialog as AstryxDialog } from "@astryxdesign/core/Dialog";
import type { DialogProps } from "@astryxdesign/core/Dialog";

export type { DialogProps };

/** SHINRAI dialog — Astryx Dialog; prefer Modal for moat-gated flows. */
export function Dialog(props: DialogProps) {
    return <AstryxDialog {...props} />;
}
