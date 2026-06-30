"use client";

import { TextInput } from "@astryxdesign/core/TextInput";
import type { TextInputProps } from "@astryxdesign/core/TextInput";
import { Field } from "@astryxdesign/core/Field";
import type { FieldProps } from "@astryxdesign/core/Field";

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

export type FormFieldProps = FieldProps;

/** SHINRAI labeled field wrapper. */
export function FormField(props: FormFieldProps) {
    return <Field {...props} />;
}
