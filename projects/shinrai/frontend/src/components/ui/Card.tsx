"use client";

import { Card as AstryxCard } from "@astryxdesign/core/Card";
import type { CardProps as AstryxCardProps } from "@astryxdesign/core/Card";

export type CardProps = AstryxCardProps;

/** SHINRAI card — glass panel styling via shinrai-card class. */
export function Card({ className, ...props }: CardProps) {
    return (
        <AstryxCard
            className={["shinrai-card", className].filter(Boolean).join(" ")}
            {...props}
        />
    );
}
