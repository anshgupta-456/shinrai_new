"use client";

/**
 * EducationSealBanner — when seals are waiting, say so once at the top.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import Link from "next/link";
import { Stamp } from "lucide-react";
import { productPath } from "@/lib/product-routes";

interface EducationSealBannerProps {
    locale: string;
    gradingPending: number;
    examPending: number;
}

export function EducationSealBanner({
    locale,
    gradingPending,
    examPending,
}: EducationSealBannerProps) {
    const total = gradingPending + examPending;
    if (total <= 0) return null;

    const ja = locale === "ja";
    const parts: string[] = [];
    if (gradingPending > 0) {
        parts.push(ja ? `採点 ${gradingPending} 件` : `${gradingPending} grade${gradingPending > 1 ? "s" : ""}`);
    }
    if (examPending > 0) {
        parts.push(ja ? `試験 ${examPending} 件` : `${examPending} exam${examPending > 1 ? "s" : ""}`);
    }

    const href =
        gradingPending > 0
            ? productPath("education", "grading")
            : productPath("education", "exams");
    const targetId = gradingPending > 0 ? "grading-pending-approvals" : "exams-pending-approvals";

    return (
        <Link href={`${href}#${targetId}`} className="edu-seal-banner">
            <span className="edu-seal-banner-icon" aria-hidden="true">
                <Stamp className="h-4 w-4" strokeWidth={1.75} />
            </span>
            <span className="edu-seal-banner-body">
                <span className="edu-seal-banner-title">
                    {ja ? "印鑑をお待ちしています" : "Awaiting your seal"}
                </span>
                <span className="edu-seal-banner-detail">{parts.join(ja ? " · " : " · ")}</span>
            </span>
            <span className="edu-seal-banner-count tabular">{total}</span>
        </Link>
    );
}
