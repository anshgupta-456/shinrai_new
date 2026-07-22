/** Inline nav glyphs — stroke-only, token-colored, no external icon deps. */

type IconProps = { className?: string };

export function NavIconHome({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <path d="M4 11.5 12 4l8 7.5" />
            <path d="M6 10.5V20h12v-9.5" />
            <path d="M10 20v-5h4v5" />
        </svg>
    );
}

export function NavIconAssistant({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <path d="M12 3c-4 0-7 2.5-7 6v8l3-2 2 2 2-2 2 2 2-2 3 2V9c0-3.5-3-6-7-6z" strokeLinejoin="round" />
            <circle cx="9" cy="10" r="1" fill="currentColor" stroke="none" />
            <circle cx="15" cy="10" r="1" fill="currentColor" stroke="none" />
        </svg>
    );
}

export function NavIconEmail({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <rect x="3" y="5" width="18" height="14" rx="2" />
            <path d="m3 7 9 6 9-6" strokeLinejoin="round" />
        </svg>
    );
}

export function NavIconCalendar({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <rect x="3" y="4" width="18" height="18" rx="2" />
            <path d="M3 10h18M8 2v4M16 2v4" strokeLinecap="round" />
        </svg>
    );
}

export function NavIconMeetings({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <path d="M4 6h16v12H4z" strokeLinejoin="round" />
            <path d="M8 10h8M8 14h5" strokeLinecap="round" />
        </svg>
    );
}

export function NavIconFiles({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <path d="M8 4h8l4 4v12H8z" strokeLinejoin="round" />
            <path d="M16 4v4h4" strokeLinejoin="round" />
        </svg>
    );
}

export function NavIconBrain({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <circle cx="11" cy="11" r="7" />
            <path d="m20 20-4-4" strokeLinecap="round" />
        </svg>
    );
}

export function NavIconSearch({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <circle cx="11" cy="11" r="7" />
            <path d="m20 20-4-4" strokeLinecap="round" />
        </svg>
    );
}

export function NavIconApprovals({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <circle cx="12" cy="12" r="9" />
            <path d="m8 12 2.5 2.5L16 9" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
    );
}

/** Header notification bell — stroke-only, matches nav glyph weight. */
export function NavIconBell({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <path d="M18 8a6 6 0 1 0-12 0c0 7-3 7-3 7h18s-3 0-3-7" strokeLinejoin="round" />
            <path d="M13.73 21a2 2 0 0 1-3.46 0" strokeLinecap="round" />
        </svg>
    );
}

export function NavIconSettings({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <circle cx="12" cy="12" r="3" />
            <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41" strokeLinecap="round" />
        </svg>
    );
}

export function NavIconGrading({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <path d="M6 4h12v16H6z" strokeLinejoin="round" />
            <path d="M9 8h6M9 12h6M9 16h4" strokeLinecap="round" />
        </svg>
    );
}

export function NavIconExams({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <path d="M7 3h7l5 5v13H7z" strokeLinejoin="round" />
            <path d="M14 3v5h5" strokeLinejoin="round" />
            <path d="M10 13h6M10 17h4" strokeLinecap="round" />
        </svg>
    );
}

export function NavIconRfqCockpit({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <path d="M4 7h16v12H4z" strokeLinejoin="round" />
            <path d="M4 11h16" strokeLinecap="round" />
            <path d="M9 7V5a3 3 0 0 1 6 0v2" strokeLinecap="round" />
        </svg>
    );
}

export function NavIconSketch({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <path d="M4 20h16" strokeLinecap="round" />
            <path d="m14 4 6 6-9 9H5v-6z" strokeLinejoin="round" />
            <path d="m13 5 6 6" strokeLinecap="round" />
        </svg>
    );
}

export function NavIconQuotes({ className = "h-4 w-4" }: IconProps) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <path d="M7 3h7l5 5v13H7z" strokeLinejoin="round" />
            <path d="M14 3v5h5" strokeLinejoin="round" />
            <path d="M9 15h6" strokeLinecap="round" />
            <path d="M9 11h4" strokeLinecap="round" />
        </svg>
    );
}

const NAV_ICONS = {
    home: NavIconHome,
    assistant: NavIconAssistant,
    email: NavIconEmail,
    calendar: NavIconCalendar,
    meetings: NavIconMeetings,
    files: NavIconFiles,
    brain: NavIconBrain,
    approvals: NavIconApprovals,
    settings: NavIconSettings,
    grading: NavIconGrading,
    exams: NavIconExams,
    rfqCockpit: NavIconRfqCockpit,
    sketch: NavIconSketch,
    quotes: NavIconQuotes,
} as const;

export function NavIcon({ name, className = "" }: { name: keyof typeof NAV_ICONS; className?: string }) {
    const Icon = NAV_ICONS[name];
    if (!Icon) return null;
    return <Icon className={`h-4 w-4 shrink-0 ${className}`.trim()} />;
}
