/** Core SQLite and blob paths. */
import { dirname, join } from "node:path";

export function coreDbPath(): string {
    return process.env.SHINRAI_DB_PATH || "./.dev-data/shinrai.db";
}

export function blobRootForProduct(_product: string): string {
    return join(dirname(coreDbPath()), "blobs");
}
