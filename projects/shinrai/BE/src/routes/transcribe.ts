/**
 * routes/transcribe.ts — synchronous dictation for composer voice input (P9·1 stretch).
 * POST /agent/transcribe?filename=  body = RAW audio bytes → { text, language }.
 * Proxies to the on-prem ASR sidecar; does NOT persist files or index GBrain.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { raw, Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";

const MAX_DICTATION_BYTES = 10 * 1024 * 1024;
const ASR_TIMEOUT_MS = 120_000;

function asrUrl(): string {
    // Host-side default (:8211). Compose overrides to http://asr:8211 on shinrai-net.
    return (process.env.SHINRAI_ASR_URL || "http://127.0.0.1:8211").replace(/\/+$/, "");
}

export function transcribeRouter(): Router {
    const router = Router();

    router.post(
        "/transcribe",
        requireAuth,
        raw({ type: () => true, limit: MAX_DICTATION_BYTES }),
        async (req, res) => {
            const product = productOf(req, res);
            if (product === null) return;
            res.setHeader("Cache-Control", "no-store");
            const tenant = tenantOf(res);
            const filename =
                typeof req.query.filename === "string" && req.query.filename.trim()
                    ? req.query.filename.trim().slice(0, 200)
                    : "dictation.webm";
            const bytes = req.body as Buffer;
            if (!Buffer.isBuffer(bytes) || bytes.length === 0) {
                res.status(400).json({ error: "bad_request", message: "audio bytes required" });
                return;
            }
            try {
                const form = new FormData();
                form.set("tenant_id", tenant);
                form.set("product", product);
                form.set("language", "auto");
                form.set("diarize", "0");
                form.set("file", new Blob([new Uint8Array(bytes)]), filename);
                const r = await fetch(`${asrUrl()}/transcribe`, {
                    method: "POST",
                    body: form,
                    signal: AbortSignal.timeout(ASR_TIMEOUT_MS),
                });
                if (!r.ok) {
                    res.status(502).json({
                        error: "transcribe_failed",
                        message: (await r.text()).slice(0, 200),
                    });
                    return;
                }
                const out = (await r.json()) as { text?: string; language?: string };
                const text = typeof out.text === "string" ? out.text.trim() : "";
                if (!text) {
                    res.status(422).json({ error: "empty_transcript" });
                    return;
                }
                res.json({
                    text,
                    language: typeof out.language === "string" ? out.language : "auto",
                });
            } catch (err) {
                res.status(502).json({
                    error: "transcribe_failed",
                    message: err instanceof Error ? err.message.slice(0, 200) : "asr unavailable",
                });
            }
        },
    );

    return router;
}
