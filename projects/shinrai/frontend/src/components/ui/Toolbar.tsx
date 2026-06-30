"use client";

import { Toolbar as AstryxToolbar } from "@astryxdesign/core/Toolbar";
import type { ToolbarProps as AstryxToolbarProps } from "@astryxdesign/core/Toolbar";
import { IconButton } from "@astryxdesign/core/IconButton";
import type { IconButtonProps } from "@astryxdesign/core/IconButton";

export type ToolbarProps = AstryxToolbarProps;

/** SHINRAI toolbar — edge-to-edge action bar for cockpits. */
export function Toolbar({ className, ...props }: ToolbarProps) {
    return (
        <AstryxToolbar
            className={["workspace-topbar", className].filter(Boolean).join(" ")}
            {...props}
        />
    );
}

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
