"use client";

import { useApp } from "@/lib/app-context";
import { TEXT_SCALE_VALUES } from "@/lib/text-scale";

export function FontSizeControl() {
    const { messages, textScale, decreaseTextScale, increaseTextScale, resetTextScale } = useApp();
    const canDecrease = textScale > 0;
    const canIncrease = textScale < TEXT_SCALE_VALUES.length - 1;
    const pct = Math.round(TEXT_SCALE_VALUES[textScale] * 100);

    return (
        <div
            role="group"
            aria-label={messages.textSizeLabel}
            className="flex items-center gap-0.5 rounded-full border border-[var(--line)] bg-[var(--surface)] px-1 py-0.5 text-[var(--fg)] shadow-sm"
        >
            <button
                type="button"
                className="shinrai-btn shinrai-btn-ghost h-7 min-w-7 rounded-full px-1.5 text-sm font-semibold leading-none disabled:opacity-40"
                aria-label={messages.textSizeDecrease}
                disabled={!canDecrease}
                onClick={decreaseTextScale}
            >
                A−
            </button>
            <button
                type="button"
                className="hidden min-w-[2.75rem] rounded-md px-1 text-center text-xs font-medium tabular-nums hover:bg-[color-mix(in_srgb,var(--line)_45%,transparent)] sm:inline"
                aria-label={messages.textSizeReset}
                onClick={resetTextScale}
                title={messages.textSizeReset}
            >
                {pct}%
            </button>
            <button
                type="button"
                className="shinrai-btn shinrai-btn-ghost h-7 min-w-7 rounded-full px-1.5 text-base font-semibold leading-none disabled:opacity-40"
                aria-label={messages.textSizeIncrease}
                disabled={!canIncrease}
                onClick={increaseTextScale}
            >
                A+
            </button>
        </div>
    );
}
