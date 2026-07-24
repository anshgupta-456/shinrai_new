/**
 * ShinraiHankoLogo — the login-page 信 hanko seal (circular terracotta mark).
 * Sanctioned: login · sidebar brand · assistant empty hero.
 */
export function ShinraiHankoLogo({
    size = 96,
    className = "",
}: {
    size?: number;
    className?: string;
}) {
    const fontSize = Math.round(size * 0.75);

    return (
        <div
            className={`flex shrink-0 items-center justify-center rounded-full border border-[var(--color-terracotta)]/40 font-display leading-none text-[var(--color-terracotta)] ${className}`.trim()}
            style={{ width: size, height: size, fontSize }}
            aria-hidden
            title="SHINRAI hanko"
        >
            信
        </div>
    );
}
