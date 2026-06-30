"use client";

import { DropdownMenu } from "@astryxdesign/core/DropdownMenu";
import type { DropdownMenuProps } from "@astryxdesign/core/DropdownMenu";

export type MenuProps = DropdownMenuProps;

/** SHINRAI dropdown menu — Astryx DropdownMenu wrapper. */
export function Menu(props: MenuProps) {
    return <DropdownMenu {...props} />;
}
