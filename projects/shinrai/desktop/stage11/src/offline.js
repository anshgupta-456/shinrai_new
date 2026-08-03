/**
 * Offline capability profile §18 — not an error state; a capability table.
 * Gate asserts this table as a CI scenario.
 */
export const OFFLINE_CAPABILITY_TABLE = Object.freeze([
  {
    id: "open_workspaces_read_docs",
    label: "Open workspaces, read documents",
    offline: "full",
  },
  {
    id: "chat_history_search",
    label: "Read and search chat history",
    offline: "full",
  },
  {
    id: "bm25_retrieval",
    label: "BM25 retrieval",
    offline: "full",
  },
  {
    id: "dense_retrieval",
    label: "Dense retrieval",
    offline: "cached_queries_only",
  },
  {
    id: "citations_highlights",
    label: "View citations and highlighted sources",
    offline: "full",
  },
  {
    id: "edit_notes_organize",
    label: "Edit notes, organize, tag, pin",
    offline: "full",
  },
  {
    id: "approve_reject_pending",
    label: "Approve or reject a pending approval",
    offline: "full",
  },
  {
    id: "execute_approved_action",
    label: "Execute an approved action",
    offline: "depends", // local write yes; email send no
  },
  {
    id: "ingest_new_document",
    label: "Ingest a new document",
    offline: "queued",
  },
  {
    id: "chat_with_model",
    label: "Chat with the model",
    offline: "no", // composer disabled with reason
  },
  {
    id: "agent_workflows",
    label: "Agent workflows",
    offline: "paused", // resume on reconnect
  },
]);

export function capabilityFor(id) {
  return OFFLINE_CAPABILITY_TABLE.find((c) => c.id === id) || null;
}

/**
 * Resolve what the UI/runtime may do for a feature while offline.
 * Returns { allowed, mode, reason, queue? }.
 */
export function resolveOfflineAction(capabilityId, { actionKind = null, denseCacheHit = false } = {}) {
  const cap = capabilityFor(capabilityId);
  if (!cap) {
    return { allowed: false, mode: "unknown", reason: "unknown_capability" };
  }
  switch (cap.offline) {
    case "full":
      return { allowed: true, mode: "full", reason: null };
    case "cached_queries_only":
      return denseCacheHit
        ? { allowed: true, mode: "cached", reason: null }
        : {
            allowed: false,
            mode: "cached_queries_only",
            reason: "dense_query_embedding_requires_server",
          };
    case "depends":
      if (actionKind === "local_file_write" || actionKind === "vault_put") {
        return { allowed: true, mode: "local", reason: null };
      }
      if (actionKind === "email_send" || actionKind === "calendar_write") {
        return {
          allowed: false,
          mode: "depends",
          reason: "requires_network_executor",
        };
      }
      return { allowed: false, mode: "depends", reason: "unspecified_action" };
    case "queued":
      return {
        allowed: true,
        mode: "queued",
        reason: "queued_until_online",
        queue: true,
      };
    case "no":
      return {
        allowed: false,
        mode: "no",
        reason: "composer_disabled_offline",
        ui: "disable_composer",
      };
    case "paused":
      return {
        allowed: false,
        mode: "paused",
        reason: "workflow_paused_until_reconnect",
        resume_on_reconnect: true,
      };
    default:
      return { allowed: false, mode: cap.offline, reason: "unhandled" };
  }
}

/** Feature degrade — never full-app error page. */
export function featureDegrade(capabilityId, ctx = {}) {
  const r = resolveOfflineAction(capabilityId, ctx);
  return {
    app_usable: true, // rule 2: degrade at the feature, never the app
    feature: capabilityId,
    ...r,
  };
}
