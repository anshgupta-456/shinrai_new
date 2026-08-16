/**
 * WR-2 plane DB helper — shared by project/graph modules.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import type Database from "better-sqlite3";
import { getDb, getFactoryDb } from "../../db/shinraiDb.ts";
import type { Product } from "../product.ts";

export function planeDb(product: Product): Database.Database {
    const plane = product === "factory" ? getFactoryDb() : getDb();
    return (plane as unknown as { db: Database.Database }).db;
}

export function nowIso(): string {
    return new Date().toISOString();
}
