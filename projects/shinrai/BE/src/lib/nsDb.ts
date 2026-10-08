/**
 * nsDb.ts — route namespace opens to the correct DB plane (Core vs FACTORY).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import type { Product } from "./product.ts";
import type { FileRow, ShinraiDB, ShinraiHandle } from "../types/shinraiDb.d.ts";
import { getDb, getFactoryDb, openDbAt } from "../db/shinraiDb.ts";
import {
    isLocalFirst,
    listLocalGoogleAccountNamespaces,
    listLocalImapAccountNamespaces,
} from "./localFirst/index.ts";

export { coreDbPath, factoryDbPath } from "./dbPaths.ts";

/** Open a namespace handle on the correct DB plane (fail-closed). */
export function openNs(tenantId: string, product: Product): ShinraiHandle {
    if (product === "factory") return getFactoryDb().open(tenantId, product);
    return getDb().open(tenantId, product);
}

export function listAllGoogleAccountNamespaces(): { tenant_id: string; product: Product }[] {
    if (isLocalFirst()) {
        return listLocalGoogleAccountNamespaces();
    }
    const rows = [...getDb().listGoogleAccountNamespaces(), ...getFactoryDb().listGoogleAccountNamespaces()];
    rows.sort((a, b) => a.tenant_id.localeCompare(b.tenant_id) || a.product.localeCompare(b.product));
    return rows;
}

export function listAllImapAccountNamespaces(): { tenant_id: string; product: Product }[] {
    if (isLocalFirst()) {
        return listLocalImapAccountNamespaces();
    }
    const rows = [...getDb().listImapAccountNamespaces(), ...getFactoryDb().listImapAccountNamespaces()];
    rows.sort((a, b) => a.tenant_id.localeCompare(b.tenant_id) || a.product.localeCompare(b.product));
    return rows;
}

/** File rows a parse/transcribe job was still working on, on both planes (lib/interruptedJobs.ts). */
export function listAllFilesWithStatus(statuses: readonly string[]): FileRow[] {
    // Local-first keeps Corporate/Education files in the workspace catalog, not in the Core plane.
    const core = isLocalFirst() ? [] : getDb().listFilesWithStatus(statuses);
    return [...core, ...getFactoryDb().listFilesWithStatus(statuses)];
}

/** Documents that failed on an unavailable service, on both planes (lib/interruptedJobs.ts retry sweep). */
export function listAllRetryableFailedFiles(): FileRow[] {
    const core = isLocalFirst() ? [] : getDb().listRetryableFailedFiles();
    return [...core, ...getFactoryDb().listRetryableFailedFiles()];
}

export function openTestPlanes(corePath: string, factoryPath: string): {
    core: ShinraiDB;
    factory: ShinraiDB;
    close: () => void;
} {
    const core = openDbAt(corePath, "core");
    const factory = openDbAt(factoryPath, "factory");
    return {
        core,
        factory,
        close: () => {
            core.close();
            factory.close();
        },
    };
}
