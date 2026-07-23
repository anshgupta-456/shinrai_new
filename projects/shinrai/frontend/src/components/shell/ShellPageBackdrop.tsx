/**
 * ShellPageBackdrop — subtle bg-japan wash behind every authenticated shell page.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { BG_JAPAN_URL } from "@/lib/brandAssets";

export function ShellPageBackdrop() {
    return (
        <>
            <div
                className="pointer-events-none absolute inset-0 z-0 bg-cover bg-center bg-no-repeat opacity-[0.22]"
                style={{ backgroundImage: `url(${BG_JAPAN_URL})` }}
                aria-hidden
            />
            <div
                className="pointer-events-none absolute inset-0 z-0 bg-gradient-to-b from-white/50 via-white/30 to-[#f6f8fc]/88"
                aria-hidden
            />
                className="page-japan-backdrop-photo opacity-[0.22]"
                style={{ backgroundImage: `url(${BG_JAPAN_URL})` }}
                aria-hidden
            />
            <div className="page-japan-backdrop-wash" aria-hidden />
        </>
    );
}

/** Full-page wash for scroll roots (assistant, email, calendar, …). */
export function PageJapanBackdrop() {
    return (
        <>
            <div
                className="page-japan-backdrop-photo"
                style={{ backgroundImage: `url(${BG_JAPAN_URL})` }}
                aria-hidden
            />
            <div className="page-japan-backdrop-wash" aria-hidden />
        </>
    );
}

/** Hero card wash — PageHeader / KB / meetings hero parity. */
export function HeroJapanBackdrop({ className = "opacity-60" }: { className?: string }) {
    return (
        <>
            <div
                className={`pointer-events-none absolute inset-0 bg-no-repeat ${className}`}
                style={{ backgroundImage: `url(${BG_JAPAN_URL})`, backgroundSize: "100% 100%" }}
                aria-hidden
            />
            <div
                className="pointer-events-none absolute inset-0 bg-gradient-to-r from-white via-white/60 to-white/10"
                aria-hidden
            />
        </>
    );
}
