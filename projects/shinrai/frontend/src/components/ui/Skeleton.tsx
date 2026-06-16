/** Loading placeholders — DESIGN-LANGUAGE §6: no spinner-only loading. */

export function Skeleton({ className = "" }: { className?: string }) {
    return <div className={`shinrai-skeleton ${className}`.trim()} aria-hidden="true" />;
}

/** Staggered turn placeholders while an existing chat hydrates. */
export function SkeletonChatTurns() {
    return (
        <div className="flex flex-col gap-6 skeleton-chat-turns" aria-hidden="true">
            <div className="flex justify-end">
                <Skeleton className="h-14 w-[min(100%,14rem)] rounded-xl" />
            </div>
            <div className="space-y-2.5">
                <Skeleton className="h-28 w-[min(100%,28rem)] rounded-xl" />
                <Skeleton className="h-3 w-20" />
            </div>
            <div className="flex justify-end">
                <Skeleton className="h-10 w-[min(100%,10rem)] rounded-xl" />
            </div>
            <div className="space-y-2.5">
                <Skeleton className="h-20 w-[min(100%,22rem)] rounded-xl" />
                <Skeleton className="h-3 w-16" />
            </div>
        </div>
    );
}

export function SkeletonText({ lines = 3 }: { lines?: number }) {
    return (
        <div className="space-y-2.5" aria-hidden="true">
            {Array.from({ length: lines }, (_, i) => (
                <Skeleton key={i} className={`h-3 ${i === lines - 1 ? "w-3/5" : "w-full"}`} />
            ))}
        </div>
    );
}

export function SkeletonSubmissionList({ count = 5 }: { count?: number }) {
    return (
        <ul className="divide-y divide-[var(--line)]" aria-hidden="true">
            {Array.from({ length: count }, (_, i) => (
                <li key={i} className="flex items-center gap-3 px-3 py-3">
                    <div className="min-w-0 flex-1 space-y-1.5">
                        <Skeleton className="h-3.5 w-3/5" />
                        <Skeleton className="h-2.5 w-2/5" />
                    </div>
                    <Skeleton className="h-5 w-16 rounded-full" />
                </li>
            ))}
        </ul>
    );
}

export function SkeletonThreadList({ count = 6 }: { count?: number }) {
    return (
        <ul className="divide-y divide-[var(--line)]" aria-hidden="true">
            {Array.from({ length: count }, (_, i) => (
                <li key={i} className="flex gap-3 px-3 py-2.5">
                    <Skeleton className="h-9 w-9 shrink-0 rounded-full" />
                    <div className="min-w-0 flex-1 space-y-1.5">
                        <div className="flex justify-between gap-2">
                            <Skeleton className="h-3.5 w-2/5" />
                            <Skeleton className="h-3 w-10" />
                        </div>
                        <Skeleton className="h-3 w-4/5" />
                        <Skeleton className="h-2.5 w-full" />
                    </div>
                </li>
            ))}
        </ul>
    );
}

export function SkeletonCalendarGrid() {
    return (
        <div className="flex flex-1 flex-col gap-2 p-4" aria-hidden="true">
            <Skeleton className="h-8 w-48" />
            <div className="grid flex-1 grid-cols-8 gap-1">
                {Array.from({ length: 8 * 10 }, (_, i) => (
                    <Skeleton key={i} className="min-h-[2.5rem] rounded-md" />
                ))}
            </div>
        </div>
    );
}

/** Ranked knowledge hits while GBrain search runs. */
export function SkeletonBrainResults({ count = 5 }: { count?: number }) {
    return (
        <ul className="brain-results-skeleton space-y-3" aria-hidden="true">
            {Array.from({ length: count }, (_, i) => (
                <li key={i} className="brain-result-skeleton-card">
                    <div className="flex items-center justify-between gap-3">
                        <div className="flex min-w-0 flex-1 items-center gap-2">
                            <Skeleton className="h-4 w-6 shrink-0 rounded" />
                            <Skeleton className="h-4 w-2/5" />
                        </div>
                        <Skeleton className="h-3 w-12 shrink-0" />
                    </div>
                    <Skeleton className="mt-2 h-2 w-24" />
                    <div className="mt-3 space-y-2">
                        <Skeleton className="h-3 w-full" />
                        <Skeleton className="h-3 w-[92%]" />
                        <Skeleton className="h-3 w-4/5" />
                    </div>
                </li>
            ))}
        </ul>
    );
}

/** File list rows while the files table hydrates. */
export function SkeletonFileList({ count = 6 }: { count?: number }) {
    return (
        <ul className="files-file-list-skeleton divide-y divide-[var(--line)]" aria-hidden="true">
            {Array.from({ length: count }, (_, i) => (
                <li key={i} className="flex items-center gap-3 px-3 py-3">
                    <Skeleton className="h-9 w-9 shrink-0 rounded-lg" />
                    <div className="min-w-0 flex-1 space-y-1.5">
                        <Skeleton className="h-3.5 w-3/5" />
                        <Skeleton className="h-2.5 w-2/5" />
                    </div>
                    <Skeleton className="h-5 w-20 rounded-full" />
                </li>
            ))}
        </ul>
    );
}

/** Page-shaped placeholder for PDF/image original view, or text lines for extracted. */
export function SkeletonFilePage({ pdf = true }: { pdf?: boolean }) {
    if (pdf) {
        return (
            <div className="files-page-skeleton space-y-3" aria-hidden="true">
                <Skeleton className="h-3 w-28" />
                <Skeleton className="aspect-[3/4] w-full max-w-md rounded-lg" />
            </div>
        );
    }
    return (
        <div className="files-page-skeleton space-y-2.5 p-1" aria-hidden="true">
            <Skeleton className="h-3 w-40" />
            <Skeleton className="h-3 w-full" />
            <Skeleton className="h-3 w-[94%]" />
            <Skeleton className="h-3 w-[88%]" />
            <Skeleton className="h-3 w-[72%]" />
        </div>
    );
}

/** Exam source rows while the source list hydrates. */
export function SkeletonExamSourceList({ count = 5 }: { count?: number }) {
    return (
        <ul className="divide-y divide-[var(--line)]" aria-hidden="true">
            {Array.from({ length: count }, (_, i) => (
                <li key={i} className="flex items-center gap-3 px-3 py-3">
                    <div className="min-w-0 flex-1 space-y-1.5">
                        <Skeleton className="h-3.5 w-3/5" />
                        <Skeleton className="h-2.5 w-2/5" />
                    </div>
                    <Skeleton className="h-5 w-16 rounded-full" />
                </li>
            ))}
        </ul>
    );
}

export function LoadingPane({ label }: { label: string }) {
    return (
        <div
            className="flex min-h-0 flex-1 flex-col items-center justify-center gap-4 p-8"
            role="status"
            aria-live="polite"
        >
            <div className="flex items-center gap-2">
                <span className="shinrai-spinner" aria-hidden="true" />
                <span className="text-sm text-[var(--color-muted)]">{label}</span>
            </div>
            <SkeletonText lines={2} />
        </div>
    );
}
