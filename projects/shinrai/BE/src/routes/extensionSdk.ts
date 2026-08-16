/**
 * Phase 7 — Extension SDK HTTP façade (read-only contract).
 * Mounted when SHINRAI_EXTENSION_SDK=1. Never loads or executes plugins.
 */
import { Router } from "express";
import { productOf, requireAuth } from "../middleware/auth.ts";
import {
    buildSdkManifest,
    isExtensionSdkEnabled,
    listCapabilities,
    listInternalApis,
    listPublicApis,
    resolveCapability,
    SDK_CONTRACT_VERSION,
    versioningPolicy,
} from "../lib/extensionSdk/index.ts";

function requireFlag(_req: unknown, res: import("express").Response, next: () => void): void {
    if (!isExtensionSdkEnabled()) {
        res.status(404).json({ error: "not_found" });
        return;
    }
    next();
}

export function extensionSdkRouter(): Router {
    const router = Router();
    router.use(requireFlag);

    router.get("/sdk/v1/status", requireAuth, (_req, res) => {
        res.json({
            phase: "7",
            enabled: true,
            contract_version: SDK_CONTRACT_VERSION,
            purpose: "api_freeze_extension_sdk",
            plugin_runtime: false,
            marketplace: false,
            extension_execution: false,
        });
    });

    router.get("/sdk/v1/manifest", requireAuth, (req, res) => {
        if (!productOf(req, res)) return;
        const manifest = buildSdkManifest();
        if (!manifest.integrity.no_internal_leak || !manifest.integrity.no_extension_execution) {
            res.status(500).json({
                error: "internal_error",
                message: "SDK integrity check failed",
                integrity: manifest.integrity,
            });
            return;
        }
        res.json(manifest);
    });

    router.get("/sdk/v1/capabilities", requireAuth, (_req, res) => {
        res.json({
            contract_version: SDK_CONTRACT_VERSION,
            capabilities: listCapabilities(),
            executable_by_extension: false,
        });
    });

    router.get("/sdk/v1/capabilities/:id", requireAuth, (req, res) => {
        const cap = resolveCapability(String(req.params.id || ""));
        if (!cap) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json(cap);
    });

    router.get("/sdk/v1/apis/public", requireAuth, (_req, res) => {
        res.json({ apis: listPublicApis() });
    });

    router.get("/sdk/v1/apis/internal", requireAuth, (_req, res) => {
        // Documented intentionally — classification only; does not expose secrets.
        res.json({ apis: listInternalApis(), note: "never_call_from_extensions" });
    });

    router.get("/sdk/v1/versioning", requireAuth, (_req, res) => {
        res.json(versioningPolicy());
    });

    return router;
}
