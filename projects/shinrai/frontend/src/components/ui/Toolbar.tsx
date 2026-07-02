"use client";

import { IconButton } from "@astryxdesign/core/IconButton";
import type { IconButtonProps } from "@astryxdesign/core/IconButton";

export type IconBtnProps = IconButtonProps;

/** SHINRAI icon button — ghost toolbar affordance. */
export function IconBtn({ className, ...props }: IconBtnProps) {
    return (
        <IconButton
            variant="ghost"
            className={["shinrai-btn shinrai-btn-ghost", className].filter(Boolean).join(" ")}
            {...props}
        />
    );
}
