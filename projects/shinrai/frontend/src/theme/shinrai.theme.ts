/**
 * SHINRAI Astryx theme — maps our cream/ink/terracotta/gold tokens onto
 * Astryx CSS custom properties. Built to static CSS via `npm run theme:build`.
 */
import { defineTheme } from "@astryxdesign/core/theme";

export const shinraiTheme = defineTheme({
    name: "shinrai",
    tokens: {
        "--color-accent": ["#c45c3e", "#e07a5f"],
        "--color-accent-muted": ["#c45c3e33", "#e07a5f3f"],
        "--color-on-accent": ["#ffffff", "#ffffff"],
        "--color-neutral": ["#e7e0d566", "#3d383299"],
        "--color-background-surface": ["#ffffff", "#1f1c19"],
        "--color-background-body": ["#faf6f0", "#141210"],
        "--color-background-card": ["#ffffff", "#1f1c19"],
        "--color-background-popover": ["#ffffff", "#28241f"],
        "--color-background-muted": ["#e7e0d540", "#3d383240"],
        "--color-text-primary": ["#1c1917", "#f5f0e8"],
        "--color-text-secondary": ["#78716c", "#a8a29e"],
        "--color-text-disabled": ["#a8a29e", "#6f6a64"],
        "--color-text-accent": ["#c45c3e", "#e07a5f"],
        "--color-icon-primary": ["#1c1917", "#f5f0e8"],
        "--color-icon-secondary": ["#78716c", "#a8a29e"],
        "--color-icon-accent": ["#c45c3e", "#e07a5f"],
        "--color-border": ["#e7e0d599", "#3d383266"],
        "--color-border-emphasized": ["#e7e0d5", "#3d3832"],
        "--color-success": ["#2d6a4f", "#52b788"],
        "--color-success-muted": ["#2d6a4f33", "#52b7883f"],
        "--color-on-success": ["#ffffff", "#ffffff"],
        "--color-error": ["#9b2226", "#f5394f"],
        "--color-error-muted": ["#9b222633", "#f5394f3f"],
        "--color-on-error": ["#ffffff", "#ffffff"],
        "--color-warning": ["#b8860b", "#f2c00b"],
        "--color-warning-muted": ["#b8860b33", "#f2c00b3f"],
        "--color-on-warning": ["#1c1917", "#1c1917"],
        "--radius-container": "12px",
    },
});
