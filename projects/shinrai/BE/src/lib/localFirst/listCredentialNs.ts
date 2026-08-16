/**
 * localFirst/listCredentialNs.ts — sync-loop discovery of vault namespaces under DATA_ROOT.
 */
import fs from "node:fs";
import path from "node:path";
import Database from "better-sqlite3";
import type { Product } from "../product.ts";
import { assertLocalFirstReady, isLocalFirst } from "./config.ts";

type Ns = { tenant_id: string; product: Product };

function scanWorkspaces(
    table: "google_accounts" | "imap_accounts",
    env: NodeJS.ProcessEnv = process.env,
): Ns[] {
    if (!isLocalFirst(env)) return [];
    let root: string;
    try {
        root = assertLocalFirstReady(env);
    } catch {
        return [];
    }
    const workspaces = path.join(root, "workspaces");
    if (!fs.existsSync(workspaces)) return [];
    const out: Ns[] = [];
    for (const name of fs.readdirSync(workspaces)) {
        if (!name.startsWith("ws_")) continue;
        const dir = path.join(workspaces, name);
        const manifest = path.join(dir, "workspace.json");
        const catalog = path.join(dir, "catalog.db");
        if (!fs.existsSync(manifest) || !fs.existsSync(catalog)) continue;
        let tenant = "";
        let product = "" as Product | "";
        try {
            const meta = JSON.parse(fs.readFileSync(manifest, "utf8")) as {
                tenant?: string;
                product?: string;
            };
            tenant = String(meta.tenant || "");
            product = String(meta.product || "") as Product;
        } catch {
            continue;
        }
        if (!tenant || (product !== "corporate" && product !== "education")) continue;
        try {
            const db = new Database(catalog, { readonly: true, fileMustExist: true });
            try {
                const n = (
                    db.prepare(`SELECT COUNT(*) AS n FROM ${table}`).get() as { n: number }
                ).n;
                if (n > 0) out.push({ tenant_id: tenant, product });
            } finally {
                db.close();
            }
        } catch {
            /* missing table / corrupt — skip */
        }
    }
    out.sort((a, b) => a.tenant_id.localeCompare(b.tenant_id) || a.product.localeCompare(b.product));
    return out;
}

export function listLocalGoogleAccountNamespaces(
    env: NodeJS.ProcessEnv = process.env,
): Ns[] {
    return scanWorkspaces("google_accounts", env);
}

export function listLocalImapAccountNamespaces(
    env: NodeJS.ProcessEnv = process.env,
): Ns[] {
    return scanWorkspaces("imap_accounts", env);
}
