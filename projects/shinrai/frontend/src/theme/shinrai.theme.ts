/**
 * SHINRAI Astryx theme — light-only (no OS dark / light-dark() coupling).
 * Rebuild: npm run theme:build — then re-apply light-only tokens in shinrai.theme.css
 * if the CLI re-emits light-dark().
 */
import { defineTheme } from "@astryxdesign/core/theme";

const L = {
    accent: "#3b5ccc",
    accentMuted: "#3b5ccc1f",
    onAccent: "#ffffff",
    neutral: "#e6eaf266",
    surface: "#ffffff",
    body: "#f8f9fb",
    card: "#ffffff",
    popover: "#ffffff",
    muted: "#f2f4f8",
    textPrimary: "#1f2937",
    textSecondary: "#667085",
    textDisabled: "#98a2b3",
    border: "#e6eaf2",
    borderEm: "#d7dceb",
    success: "#16a34a",
    successMuted: "#16a34a1f",
    error: "#dc2626",
    errorMuted: "#dc26261f",
    warning: "#d97706",
    warningMuted: "#d977061f",
    onWarning: "#ffffff",
} as const;

export const shinraiTheme = defineTheme({
    name: "shinrai",
    tokens: {
        "--color-accent": [L.accent, L.accent],
        "--color-accent-muted": [L.accentMuted, L.accentMuted],
        "--color-on-accent": [L.onAccent, L.onAccent],
        "--color-neutral": [L.neutral, L.neutral],
        "--color-background-surface": [L.surface, L.surface],
        "--color-background-body": [L.body, L.body],
        "--color-background-card": [L.card, L.card],
        "--color-background-popover": [L.popover, L.popover],
        "--color-background-muted": [L.muted, L.muted],
        "--color-text-primary": [L.textPrimary, L.textPrimary],
        "--color-text-secondary": [L.textSecondary, L.textSecondary],
        "--color-text-disabled": [L.textDisabled, L.textDisabled],
        "--color-text-accent": [L.accent, L.accent],
        "--color-icon-primary": [L.textPrimary, L.textPrimary],
        "--color-icon-secondary": [L.textSecondary, L.textSecondary],
        "--color-icon-accent": [L.accent, L.accent],
        "--color-border": [L.border, L.border],
        "--color-border-emphasized": [L.borderEm, L.borderEm],
        "--color-success": [L.success, L.success],
        "--color-success-muted": [L.successMuted, L.successMuted],
        "--color-on-success": [L.onAccent, L.onAccent],
        "--color-error": [L.error, L.error],
        "--color-error-muted": [L.errorMuted, L.errorMuted],
        "--color-on-error": [L.onAccent, L.onAccent],
        "--color-warning": [L.warning, L.warning],
        "--color-warning-muted": [L.warningMuted, L.warningMuted],
        "--color-on-warning": [L.onWarning, L.onWarning],
        "--radius-container": "10px",
    },
});
