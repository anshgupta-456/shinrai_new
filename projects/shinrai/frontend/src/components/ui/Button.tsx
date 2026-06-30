"use client";

import { type ReactNode } from "react";
import { Button as AstryxButton } from "@astryxdesign/core/Button";
import type { ButtonProps as AstryxButtonProps, ButtonVariant } from "@astryxdesign/core/Button";

export type ShinraiButtonVariant = "primary" | "secondary" | "ghost" | "destructive";

function mapVariant(v: ShinraiButtonVariant): ButtonVariant {
    if (v === "primary") return "primary";
    if (v === "destructive") return "destructive";
    if (v === "ghost") return "ghost";
    return "secondary";
}

function variantClass(v: ShinraiButtonVariant): string {
    if (v === "primary") return "shinrai-btn shinrai-btn-primary";
    if (v === "ghost") return "shinrai-btn shinrai-btn-ghost";
    return "shinrai-btn";
}

export interface ButtonProps
    extends Omit<AstryxButtonProps, "label" | "variant" | "children"> {
    variant?: ShinraiButtonVariant;
    children?: ReactNode;
    /** Accessible label; defaults to string children when provided. */
    label?: string;
}

/** SHINRAI button — Astryx core wrapped with our token classes. */
export function Button({
    variant = "secondary",
    className,
    children,
    label,
    icon,
    isIconOnly,
    ...rest
}: ButtonProps) {
    const accessible =
        label ??
        (typeof children === "string" ? children : isIconOnly ? "Action" : "Button");

    return (
        <AstryxButton
            variant={mapVariant(variant)}
            label={accessible}
            icon={icon}
            isIconOnly={isIconOnly}
            className={[variantClass(variant), className].filter(Boolean).join(" ")}
            {...rest}
        >
            {children}
        </AstryxButton>
    );
}
