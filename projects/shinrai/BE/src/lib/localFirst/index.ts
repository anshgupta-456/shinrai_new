/**
 * localFirst/index.ts — public barrel for Core local-first ingest/retrieve wedge.
 */
export {
    isLocalFirst,
    dataRoot,
    assertLocalFirstReady,
    LocalFirstConfigError,
    LOCAL_FIRST_ENV,
    DATA_ROOT_ENV,
} from "./config.ts";
export { workspaceIdFor, workspacePaths, ensureWorkspace } from "./workspace.ts";
export { putBlob, getBlob, contentHash, blobExists } from "./blobStore.ts";
export {
    localExtract,
    extractStub,
    extractViaProductOcr,
    chunkMarkdown,
    assertNotSparkOcr,
    resolveProductOcrEndpoint,
    productOcrBaseUrl,
    PRODUCT_OCR_ENV,
    UNLIMITED_OCR_ENV,
} from "./extract.ts";
export {
    localEmbed,
    embedStub,
    embedViaSpark,
    SPARK_EMBED_DIM,
    SPARK_URL_ENV,
    SPARK_EMBED_MODEL_ENV,
} from "./embed.ts";
export { localIngest } from "./ingest.ts";
export type { LocalIngestResult, LocalIngestOpts } from "./ingest.ts";
export { localSearch } from "./search.ts";
export type { LocalSearchResult, LocalSearchHit } from "./search.ts";
export { openLocalChatStore, LocalChatStore, resetLocalChatStoreCacheForTests } from "./chats.ts";
export type { LocalChatSearchHit, MeetingRow, MeetingUpsert } from "./chats.ts";
export { openCredentialStore } from "./credentials.ts";
export type { CredentialStore } from "./credentials.ts";
export { openMirrorStore } from "./mirrors.ts";
export type { MirrorStore } from "./mirrors.ts";
export {
    listLocalGoogleAccountNamespaces,
    listLocalImapAccountNamespaces,
} from "./listCredentialNs.ts";
export { openCatalogDb, ensureCatalogSchema } from "./catalogDb.ts";
export {
    buildConversationHistory,
    priorTurnsForHistory,
} from "./history.ts";
export type { HistoryMessage } from "./history.ts";
export { localFileBytes, parseFileMeta } from "./fileBytes.ts";
export type { LocalFileMeta } from "./fileBytes.ts";
export { localDocumentText, localDeleteDocument } from "./documentLocal.ts";
