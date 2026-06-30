"use client";

import { Button, Card, Badge } from "@/components/ui";
import { useApp } from "@/lib/app-context";

/** Dev probe — verifies Astryx primitives render in SHINRAI skin (light/dark, JA/EN). */
export default function UiProbePage() {
    const { locale } = useApp();
    const ja = locale === "ja";

    return (
        <div className="flex h-full min-h-0 flex-col gap-6 overflow-y-auto p-8">
            <h1 className="font-display text-2xl font-semibold">
                {ja ? "Astryx プリミティブ" : "Astryx Primitives"}
            </h1>
            <Card className="p-6">
                <p className="mb-4 text-sm text-[var(--color-muted)]">
                    {ja
                        ? "SHINRAI トークンでテーマされた Astryx ラッパー"
                        : "Astryx wrappers themed with SHINRAI tokens"}
                </p>
                <div className="flex flex-wrap items-center gap-3">
                    <Button variant="primary" label={ja ? "プライマリ" : "Primary"} />
                    <Button variant="ghost" label={ja ? "ゴースト" : "Ghost"} />
                    <Button variant="secondary" label={ja ? "セカンダリ" : "Secondary"} />
                    <Badge label={ja ? "新着" : "New"} />
                </div>
            </Card>
        </div>
    );
}
