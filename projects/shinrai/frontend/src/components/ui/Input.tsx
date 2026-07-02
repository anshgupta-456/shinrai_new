"use client";

import { TextInput } from "@astryxdesign/core/TextInput";
import type { TextInputProps } from "@astryxdesign/core/TextInput";

export type InputProps = TextInputProps;

/** SHINRAI text input — Astryx TextInput with glass-input styling. */
export function Input({ className, ...props }: InputProps) {
    return (
        <TextInput
            className={["glass-input shinrai-field", className].filter(Boolean).join(" ")}
            {...props}
        />
    );
}
