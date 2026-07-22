/**
 * dbPaths.ts — Core vs FACTORY SQLite file paths.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { dirname, join } from "node:path";

export function coreDbPath(): string {
    return process.env.SHINRAI_DB_PATH || "./.dev-data/shinrai.db";
}

export function factoryDbPath(): string {
    if (process.env.SHINRAI_FACTORY_DB_PATH?.trim()) {
        return process.env.SHINRAI_FACTORY_DB_PATH.trim();
    }
    return join(dirname(coreDbPath()), "factory", "shinrai.db");
}

export function blobRootForProduct(product: string): string {
    const dbPath = product === "factory" ? factoryDbPath() : coreDbPath();
    return join(dirname(dbPath), "blobs");
}
