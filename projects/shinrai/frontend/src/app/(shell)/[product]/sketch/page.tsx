"use client";

import { useCallback, useMemo, useState } from "react";
import { useApp } from "@/lib/app-context";
import {
    agentApiBase,
    createFactoryJob,
    createFactoryJobFromIr,
    fetchFactoryScad,
    type FactoryJob,
} from "@/lib/coreClient";

const SAMPLE_IR = {
    units: "mm",
    view: "front",
    entities: [{ kind: "rect", id: "plate", corner: [0, 0], width: 100, height: 60 }],
    features: [{ kind: "hole", id: "h1", center: [50, 30], diameter: 8 }],
    ops: [{ kind: "extrude", profile: "plate", height: 12 }],
};

export default function FactorySketchPage() {
    const { session, messages, product } = useApp();
    const [job, setJob] = useState<FactoryJob | null>(null);
    const [scad, setScad] = useState("");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [copied, setCopied] = useState(false);

    const opts = useMemo(
        () => (session ? { token: session.token, product } : null),
        [session, product],
    );

    const previewSrc = previewBlob;

    const [previewBlob, setPreviewBlob] = useState<string | null>(null);

    const loadPreview = useCallback(async (jobId: string) => {
        if (!opts) return;
        const res = await fetch(`${agentApiBase()}/agent/factory/jobs/${jobId}/preview`, {
            headers: {
                Authorization: `Bearer ${opts.token}`,
                "x-shinrai-product": opts.product,
            },
        });
        if (!res.ok) return;
        const blob = await res.blob();
        setPreviewBlob(URL.createObjectURL(blob));
    }, [opts]);

    const handleFile = useCallback(
        async (file: File | null) => {
            if (!file || !opts) return;
            setBusy(true);
            setError(null);
            setCopied(false);
            setPreviewBlob(null);
            try {
                const result = await createFactoryJob(opts, file);
                setJob(result);
                if (result.scad) setScad(result.scad);
                else if (result.id) setScad(await fetchFactoryScad(opts, result.id));
                if (result.status === "ready" && result.id) await loadPreview(result.id);
            } catch (err) {
                const body = err as FactoryJob;
                setJob(body);
                setError(
                    body.errors?.join("; ") ||
                        body.clarify?.map((c) => c.message_en).join("; ") ||
                        "Upload failed",
                );
            } finally {
                setBusy(false);
            }
        },
        [opts, loadPreview],
    );

    const runSample = useCallback(async () => {
        if (!opts) return;
        setBusy(true);
        setError(null);
        setCopied(false);
        setPreviewBlob(null);
        try {
            const result = await createFactoryJobFromIr(opts, SAMPLE_IR);
            setJob(result);
            if (result.scad) setScad(result.scad);
            else if (result.id) setScad(await fetchFactoryScad(opts, result.id));
            if (result.status === "ready" && result.id) await loadPreview(result.id);
        } catch (err) {
            const body = err as FactoryJob;
            setError(body.errors?.join("; ") || "Sample failed");
        } finally {
            setBusy(false);
        }
    }, [opts, loadPreview]);

    const copyScad = useCallback(async () => {
        const text =
            scad || (job?.id && opts ? await fetchFactoryScad(opts, job.id) : "");
        if (!text) return;
        await navigator.clipboard.writeText(text);
        setCopied(true);
    }, [job, opts, scad]);

    if (product !== "factory") {
        return (
            <div className="p-6">
                <p>{messages.featureUnavailableDesc}</p>
            </div>
        );
    }

    return (
        <div className="flex min-h-0 flex-1 flex-col gap-4 p-4 md:p-6">
            <header>
                <h1 className="font-display text-2xl font-semibold tracking-tight">{messages.sketch}</h1>
                <p className="mt-1 text-sm text-[var(--color-muted)]">{messages.assistantFactorySubtitle}</p>
            </header>

            <div className="shinrai-card flex flex-wrap gap-3 p-4">
                <label className="shinrai-btn cursor-pointer">
                    {messages.factoryUploadSketch}
                    <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        hidden
                        disabled={busy || !opts}
                        onChange={(e) => void handleFile(e.target.files?.[0] ?? null)}
                    />
                </label>
                <button type="button" className="shinrai-btn shinrai-btn-ghost" disabled={busy || !opts} onClick={() => void runSample()}>
                    {messages.factorySampleIr}
                </button>
                {busy && <span className="text-sm text-[var(--color-muted)]">{messages.factoryProcessing}</span>}
                {error && <p className="w-full text-sm text-[var(--danger)]">{error}</p>}
                {job?.clarify?.length ? (
                    <ul className="w-full list-disc pl-5 text-sm text-[var(--warning)]">
                        {job.clarify.map((c) => (
                            <li key={c.code}>{c.message_en}</li>
                        ))}
                    </ul>
                ) : null}
            </div>

            <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-2">
                <section className="shinrai-card flex min-h-[280px] flex-col p-4">
                    <h2 className="mb-3 text-sm font-medium">{messages.factoryPreview}</h2>
                    {previewSrc && job?.status === "ready" ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img
                            src={previewSrc}
                            alt={messages.factoryPreview}
                            className="max-h-[420px] w-full rounded-lg object-contain bg-[color-mix(in_srgb,var(--line)_25%,transparent)]"
                        />
                    ) : (
                        <div className="grid flex-1 place-items-center rounded-lg border border-dashed border-[var(--line)] text-sm text-[var(--color-muted)]">
                            {messages.factoryUploadSketch}
                        </div>
                    )}
                </section>

                <section className="shinrai-card flex min-h-[280px] flex-col p-4">
                    <div className="mb-3 flex items-center justify-between gap-2">
                        <h2 className="text-sm font-medium">OpenSCAD</h2>
                        <button type="button" className="shinrai-btn shinrai-btn-ghost text-xs" disabled={!scad && !job?.id} onClick={() => void copyScad()}>
                            {copied ? "Copied" : messages.factoryCopyScad}
                        </button>
                    </div>
                    <pre className="min-h-0 flex-1 overflow-auto rounded-lg bg-[color-mix(in_srgb,var(--line)_20%,transparent)] p-3 text-xs leading-relaxed">
                        {scad || "// generated script appears here"}
                    </pre>
                </section>
            </div>
        </div>
    );
}
