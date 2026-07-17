/**
 * SHINRAI Astryx theme — maps our cream/ink/terracotta/gold tokens onto
 * Astryx CSS custom properties. Built to static CSS via `npm run theme:build`.
 */
import { defineTheme } from "@astryxdesign/core/theme";

export const shinraiTheme = defineTheme({
    name: "shinrai",
    tokens: {
        "--color-accent": ["#3b5ccc", "#6b84f0"],
        "--color-accent-muted": ["#3b5ccc1f", "#6b84f036"],
        "--color-on-accent": ["#ffffff", "#ffffff"],
        "--color-neutral": ["#e6eaf266", "#1e2d4599"],
        "--color-background-surface": ["#ffffff", "#111827"],
        "--color-background-body": ["#f8f9fb", "#0b1120"],
        "--color-background-card": ["#ffffff", "#111827"],
        "--color-background-popover": ["#ffffff", "#141d31"],
        "--color-background-muted": ["#f2f4f8", "#1e2d4540"],
        "--color-text-primary": ["#1f2937", "#e2e8f0"],
        "--color-text-secondary": ["#667085", "#94a3b8"],
        "--color-text-disabled": ["#98a2b3", "#5b6b85"],
        "--color-text-accent": ["#3b5ccc", "#6b84f0"],
        "--color-icon-primary": ["#1f2937", "#e2e8f0"],
        "--color-icon-secondary": ["#667085", "#94a3b8"],
        "--color-icon-accent": ["#3b5ccc", "#6b84f0"],
        "--color-border": ["#e6eaf2", "#1e2d45"],
        "--color-border-emphasized": ["#d7dceb", "#2a3a56"],
        "--color-success": ["#16a34a", "#4ade80"],
        "--color-success-muted": ["#16a34a1f", "#4ade8036"],
        "--color-on-success": ["#ffffff", "#ffffff"],
        "--color-error": ["#dc2626", "#f87171"],
        "--color-error-muted": ["#dc26261f", "#f8717136"],
        "--color-on-error": ["#ffffff", "#ffffff"],
        "--color-warning": ["#d97706", "#fbbf24"],
        "--color-warning-muted": ["#d977061f", "#fbbf2436"],
        "--color-on-warning": ["#ffffff", "#1f2937"],
        "--radius-container": "10px",
    },
});
