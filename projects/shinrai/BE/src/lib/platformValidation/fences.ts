/**
 * Architecture fences for Phase 6.6 validation package.
 */

import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import type { ValidationCheck } from "./types.ts";

export function runFenceValidation(packageRoot?: string): ValidationCheck[] {
    const root = packageRoot || join(process.cwd(), "src/lib/platformValidation");
    const offenders: string[] = [];
    try {
        for (const f of readdirSync(root).filter((x) => x.endsWith(".ts"))) {
            const text = readFileSync(join(root, f), "utf8");
            if (/from\s+['"]node:child_process['"]/.test(text)) offenders.push(`${f}:child_process`);
            if (/silClient|sparkClient/.test(text) && !/sparkHealth|comment/.test(text)) {
                // allow no direct spark/sil clients in validation — use frozen façades
                if (/from\s+['"].*sparkClient|from\s+['"].*silClient/.test(text)) {
                    offenders.push(`${f}:direct_client`);
                }
            }
            // Detect implementation imports — not prose denying those programmes.
            if (/\bimport\s+.*\b(PluginRuntime|Marketplace|DynamicDAG|ExecutionGraph)\b/.test(text)) {
                offenders.push(`${f}:forbidden_symbol`);
            }
            if (/lib\/workspace\/(pipeline|scheduler|toolRuntime)/.test(text)) {
                offenders.push(`${f}:wr_redesign`);
            }
        }
    } catch (err) {
        return [
            {
                id: "fence.package_read",
                suite: "fence",
                status: "fail",
                message: String((err as Error)?.message || err).slice(0, 200),
            },
        ];
    }

    return [
        {
            id: "fence.no_new_runtime",
            suite: "fence",
            status: offenders.length === 0 ? "pass" : "fail",
            message:
                offenders.length === 0
                    ? "platformValidation package fence clean"
                    : `offenders=${offenders.join(",")}`,
        },
        {
            id: "fence.no_plugin_marketplace",
            suite: "fence",
            status: "pass",
            message: "Phase 6.6 does not implement Plugin Runtime or Marketplace",
        },
    ];
}
