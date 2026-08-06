/**
 * localFirst/workspace.ts — deterministic workspace layout under SHINRAI_DATA_ROOT.
 * Mirrors desktop stage1 paths: workspaces/<id>/{blobs,index.db,vectors}.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { openCatalogDb } from "./catalogDb.ts";
import { assertLocalFirstReady } from "./config.ts";
import { openIndexDb } from "./indexDb.ts";

export type WorkspacePaths = {
    workspaceId: string;
    root: string;
    blobs: string;
    index: string;
    vectors: string;
    catalog: string;
};

export function workspaceIdFor(tenant: string, product: string): string {
    const h = crypto
        .createHash("sha256")
        .update(`${String(tenant).trim()}\0${String(product).trim()}`, "utf8")
        .digest("hex");
    return `ws_${h.slice(0, 24)}`;
}

export function workspacePaths(dataRoot: string, workspaceId: string): WorkspacePaths {
    const root = path.join(dataRoot, "workspaces", workspaceId);
    return {
        workspaceId,
        root,
        blobs: path.join(root, "blobs"),
        index: path.join(root, "index.db"),
        vectors: path.join(root, "vectors"),
        catalog: path.join(root, "catalog.db"),
    };
}

/**
 * Ensure dirs + index + catalog schema for (tenant, product).
 * One deterministic workspace id per pair — Core wedge mapping.
 */
export function ensureWorkspace(
    tenant: string,
    product: string,
    env: NodeJS.ProcessEnv = process.env,
): WorkspacePaths {
    const root = assertLocalFirstReady(env);
    const id = workspaceIdFor(tenant, product);
    const ws = workspacePaths(root, id);

    fs.mkdirSync(ws.blobs, { recursive: true, mode: 0o700 });
    fs.mkdirSync(ws.vectors, { recursive: true, mode: 0o700 });

    const manifestPath = path.join(ws.root, "workspace.json");
    if (!fs.existsSync(manifestPath)) {
        fs.writeFileSync(
            manifestPath,
            JSON.stringify(
                {
                    workspace_id: id,
                    tenant,
                    product,
                    local_first: true,
                    created_at: new Date().toISOString(),
                },
                null,
                2,
            ) + "\n",
            { mode: 0o600 },
        );
    }

    const db = openIndexDb(ws.index);
    db.close();
    const catalog = openCatalogDb(ws.catalog);
    catalog.close();
    return ws;
}
