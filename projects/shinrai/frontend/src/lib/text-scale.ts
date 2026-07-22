/** Discrete accessibility text-size steps (index → root scale multiplier). */
export const TEXT_SCALE_VALUES = [0.875, 1, 1.125, 1.25, 1.5] as const;

export type TextScaleLevel = 0 | 1 | 2 | 3 | 4;

export const DEFAULT_TEXT_SCALE_LEVEL: TextScaleLevel = 1;

export function clampTextScaleLevel(value: unknown): TextScaleLevel {
    if (typeof value !== "number" || !Number.isFinite(value)) return DEFAULT_TEXT_SCALE_LEVEL;
    return Math.max(0, Math.min(4, Math.round(value))) as TextScaleLevel;
}

export function textScaleMultiplier(level: TextScaleLevel): number {
    return TEXT_SCALE_VALUES[level] ?? TEXT_SCALE_VALUES[DEFAULT_TEXT_SCALE_LEVEL];
}

export function applyTextScale(level: TextScaleLevel): void {
    if (typeof document === "undefined") return;
    const root = document.documentElement;
    root.style.setProperty("--text-scale", String(textScaleMultiplier(level)));
    root.dataset.textScale = String(level);
}
