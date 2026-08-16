---
title: SHINRAI Desktop Runtime — the client operating system
description: >-
  Complete architecture for the SHINRAI desktop runtime: the process model, storage
  engine, workspace runtime, local retrieval, context engine, plugin and MCP runtimes,
  agent orchestration, security model, and every lifecycle — for a local-first system
  where the desktop owns all permanent state and the Spark server owns only compute.
date: 2026-07-25
last_updated: 2026-07-25
---

# SHINRAI Desktop Runtime — the client operating system

!!! abstract "What this document is"
    The desktop half of the system. [Spark GPU OS](spark-gpu-os.md) specifies the compute plane;
    the [architecture review](spark-architecture-review-2026-07-25.md) flagged the absence of this
    document as its first P0. This is that document.

    It is written to be implemented. Where a decision exists, it is made and justified rather than
    listed as an option. Where the current codebase must change, the change is named with the file
    that changes.

!!! danger "Reviewed 2026-07-26 — eight blocking defects"
    An adversarial review found defects that must close before implementation: memory budgets below
    are **not enforceable** as specified, the single-writer law is violated by this document's own
    component table, vector compaction against a live `mmap` will **SIGBUS**, `index.db` holds the
    entire corpus in **plaintext**, and the job leases lack fencing tokens. See
    [Architecture Review Board 2026-07-26 §9](spark-desktop-review-board-2026-07-26.md#9-desktop-runtime-memory-management).

    The [Implementation Feasibility Review](implementation-feasibility-review-2026-07-26.md) adds
    four platform facts that change specific mechanisms here: `PRAGMA mmap_size` is a **no-op under
    SQLCipher**, atomic rename **cannot** replace a mapped file on Windows (use generation-numbered
    files), the brute-force vector scan **exceeds its 20 ms budget above ~1.2M chunks**, and the
    server-hosted OAuth callback **contradicts** the desktop-owns-credentials model (use RFC 8252
    loopback + PKCE).

    **Scope discipline:** nothing here redesigns the server, the GPU OS, scheduling, KV cache or
    vLLM. Where the desktop must interact with those, it does so through the contracts they already
    define.

---

## 1. The thesis, and what it costs

### 1.1 The desktop is not a client

In the conventional split, the server is the product and the client is a window onto it. Invert
that and almost every desktop architecture question answers itself: **the desktop is a database
with a user interface attached, and the server is a function call.**

That single sentence has consequences most teams discover late:

- The desktop needs a **storage engine**, not a cache. It needs migrations, crash recovery,
  compaction, backup, integrity checking and a data-loss story.
- The desktop needs a **scheduler**, because it now competes with the user's own machine for CPU,
  disk and battery while doing work that used to happen in a datacentre.
- The desktop needs a **security model** with real key management, because the crown jewels are
  now on a laptop that travels.
- The desktop must be **fully useful with the network down**, because if it is not, the local-first
  claim is marketing.
- And the desktop must **never lose data**, because there is no replica. This is the hard one.

### 1.2 The five laws

Every decision in this document derives from these. When a later section seems arbitrary, check it
against these first.

| # | Law | Consequence |
|---|---|---|
| **1** | **The desktop is the sole source of truth.** | Nothing on the server is authoritative. Any server-held datum is a cache of something the desktop already has, or it is disposable. |
| **2** | **The server is disposable.** | Losing the server loses zero user data and at most one in-flight turn. There is no server-side migration that can corrupt a user. |
| **3** | **Permanent state is written once, in one place, by one process.** | Exactly one process holds a write handle per store. Every other component asks it. This kills the entire class of SQLite multi-writer bugs before it starts. |
| **4** | **Derived state is always rebuildable.** | Indexes, vectors and caches may be deleted at any moment without data loss. This is what makes the embedding-model upgrade path exist at all. |
| **5** | **The user can always get their data out.** | Export is a first-class, tested feature, not an escape hatch. A format nobody can read is not ownership. |

### 1.3 What we are building on top of

This is not greenfield. The desktop absorbs a real, working system, and the migration is most of
the engineering. Current state, as measured:

| Today | Where | What the desktop does with it |
|---|---|---|
| Express 4 + TypeScript, `better-sqlite3`, WAL, `busy_timeout=5000` | `BE/src/app.ts`, `BE/src/db/shinraiDb.ts` | Becomes the **Core process**. Keeps the DB layer, loses the HTTP surface |
| 19 core tables + 3 factory tables, `(tenant_id, product)` on every row | `BE/src/db/shinraiDb.ts` | Becomes `catalog.db`, re-scoped from tenant to **workspace** |
| Blobs at `{dir}/blobs/{tenant}/{product}/{fileId}{ext}` | `BE/src/lib/blobStore.ts` | Becomes **content-addressed** — see [§7](#7-blob-manager-file-manager-and-the-watcher) |
| GBrain: one SQLite per `(tenant, product)`, float32 `emb` BLOBs, brute-force `np.vstack` scan, Sudachi wakati + FTS5, RRF at `k=60 / 0.7 / 0.3` | `brain/shinrai_gbrain/nsstore.py` | Becomes `index.db` + the **native index worker**. The algorithm survives; the Python and the full-matrix scan do not |
| Ingest sidecar: stateless, JVM + LibreOffice + PaddleOCR | `ingest/` | **Stays on the server.** The desktop ships no JVM and no OCR models |
| Hermes: 5 Python gateways, `~/.shinrai/runtime/*/state.db`, schema v15 | `agents/hermes/` | **Retired on the desktop** — see [§16](#16-agent-runtime-and-the-workflow-engine) |
| In-memory ingest queue, concurrency 1, status in `files.meta` JSON | `BE/src/routes/ingest.ts` | Becomes a **durable job store**. Today a crash mid-ingest loses the queue |
| No migration framework: `CREATE TABLE IF NOT EXISTS` plus `ALTER TABLE` in try/catch | `BE/src/db/shinraiDb.ts` | **Replaced.** This is survivable on a server you control and unacceptable on ten thousand laptops |

### 1.4 Two defects inherited from the current code, fixed here

Both were found by reading the source, and both must be fixed in the desktop rather than carried
across.

!!! danger "One secret is doing two incompatible jobs"
    `google/tokenStore.ts` derives the AES-256-GCM key for OAuth refresh tokens as
    `SHA256(SHINRAI_MOAT_SECRET)` — the same secret that signs approval tokens. That couples two
    things that must be independent: **rotating the moat signing key silently destroys every stored
    credential**, and any exposure of the signing key is also an exposure of every OAuth token,
    GitHub PAT and IMAP password in the database.

    The desktop separates them by construction. Both keys are HKDF-derived from the workspace data
    key with distinct info labels, so they rotate independently and neither can be computed from the
    other. See [§19.2](#192-the-key-hierarchy).

!!! danger "Conversation history has two owners"
    Turns are persisted in Core BE's `chat_turns` **and** in Hermes `state.db`, and the runtime
    replays from the latter. Two stores holding the same conversation with no reconciliation is a
    divergence waiting to be discovered by a user whose history is missing turns after a runtime
    reset.

    The desktop has exactly one conversation store: `catalog.db`. This is a large part of why the
    vendored Hermes runtime does not survive the port.

### 1.5 The footprint budget

An architecture that ignores resident memory produces a product that people quit. Targets, enforced
by the [memory manager](#25-memory-management) and asserted in CI:

| State | Target RSS | Breakdown |
|---|---:|---|
| Idle, no workspace open | **≤ 260 MB** | main 70 · renderer 130 · core 60 |
| One workspace, 20k chunks, idle | **≤ 420 MB** | above + index worker 90 · mmap 20 |
| Active chat with retrieval | **≤ 700 MB** | above + transient buffers |
| Large workspace, 500k chunks | **+ 576 MB mapped** | int8 vectors 512 MB + binary 64 MB, page-cache backed and evictable |
| Hard ceiling before forced workspace unload | **1.6 GB** | excluding evictable mappings |

Footprint targets are the **product plane** (Main · one Renderer · shinrai-core / index /
ingest / plugin hosts). Chromium system utilities (Network, GPU, Storage, …) are tracked in
fleet `total_rss` and the hard ceiling, but do **not** count against the 260 / 420 / 700 MB
lines — otherwise a stock Electron helper would falsify §1.5 without a product leak.

**Minimum machine:** 4 cores, 8 GB RAM, 10 GB free disk. **Recommended:** 8 cores, 16 GB, SSD.
Publish this. A product whose data plane lives on the client and whose system requirements are
unstated will be deployed onto 4 GB fleet laptops and blamed for it.

---

## 2. Process model

### 2.1 The runtime and why

**Electron, not Tauri.** Tauri's memory advantage is real and the recommendation still goes the
other way, for one decisive reason: the data plane being ported is roughly ten thousand lines of
TypeScript whose correctness includes **HMAC byte-parity between Python and Node**, proven by a
20/20 test suite. A Rust rewrite re-opens a proven invariant to win perhaps 120 MB. That is a bad
trade against a sacred invariant.

The cost is paid down deliberately: exactly **one renderer**, utility processes rather than hidden
BrowserWindows, V8 heap caps on every child, and the vector tier in native code rather than JS.

**No containers on the desktop.** The user's list asks for "desktop containers" and the honest
answer is that containers are the wrong primitive on a client. Docker Desktop is a licensing,
performance and support problem in enterprise deployment, and it cannot be a prerequisite for
opening a document. The desktop's isolation primitives are **OS sandbox profiles** (App Sandbox and
`seatbelt` on macOS, AppContainer plus job objects on Windows, `bwrap` plus seccomp on Linux),
**process boundaries**, and **WASM**. Python sidecars ship as embedded interpreters inside the app
bundle where unavoidable — and [§16](#16-agent-runtime-and-the-workflow-engine) removes the last
reason to have one.

### 2.2 The processes

```mermaid
graph TB
    subgraph trusted ["TRUSTED — holds keys and write handles"]
        MAIN["<b>Main</b> · Electron<br/>supervisor · windows · OS integration<br/>keychain broker · updater<br/><i>no user data logic</i>"]
        CORE["<b>Core</b> · utilityProcess<br/>catalog.db writer · workspace registry<br/>MOAT · credentials · job store<br/>agent orchestrator · MCP broker"]
    end
    subgraph semi ["SEMI-TRUSTED — workspace-scoped, no keys"]
        IDX["<b>Index worker</b> ×N<br/>one per open workspace<br/>index.db · vectors · BM25<br/>native Rust addon"]
        ING["<b>Ingest workers</b> ×2<br/>hashing · chunk assembly<br/>upload orchestration"]
        WATCH["<b>Watcher</b><br/>native FS events<br/>debounce · reconcile"]
    end
    subgraph untrusted ["UNTRUSTED — sandboxed, capability-gated"]
        UI["<b>Renderer</b> ×1<br/>React UI<br/>contextIsolation · sandbox<br/><i>no Node, no fs</i>"]
        PLG["<b>Plugin hosts</b> ×N<br/>WASM or sandboxed proc"]
        MCPS["<b>MCP servers</b> ×N<br/>child proc · stdio"]
    end
    OS[("OS keychain")]
    SPARK[["Spark<br/>compute plane"]]

    MAIN <-->|"MessagePort"| CORE
    MAIN -->|"port handshake"| UI
    UI <-->|"typed RPC over MessagePort"| CORE
    CORE <-->|"MessagePort"| IDX
    CORE <-->|"MessagePort"| ING
    CORE <-->|"MessagePort"| WATCH
    CORE <-->|"capability RPC"| PLG
    CORE <-->|"JSON-RPC / stdio"| MCPS
    MAIN <-->|"unwrap device key"| OS
    CORE -->|"gRPC / mTLS"| SPARK
    ING -->|"bytes for transform"| SPARK

    classDef t fill:#0b3d2e,stroke:#1f8a5f,color:#eaf7f0
    classDef s fill:#1f2a44,stroke:#4a6fa5,color:#e8eefc
    classDef u fill:#4a1f1f,stroke:#a55050,color:#fbeaea
    class MAIN,CORE t
    class IDX,ING,WATCH s
    class UI,PLG,MCPS u
```

| Process | Count | Trust | Owns | Dies how |
|---|---|---|---|---|
| **Main** | 1 | Trusted | Window lifecycle, OS menus, protocol handlers, the updater, the keychain broker. Deliberately holds **no** user data logic so its large attack surface is not also a data surface | Takes the app with it |
| **Core** | 1 | Trusted | The write handle to `app.db` and every `catalog.db`. MOAT signing. Credential decryption. The durable job store. Agent orchestration. The MCP broker and policy engine | Restarts in ≤ 800 ms; in-flight turns resume from the journal |
| **Index worker** | 1 per open workspace | Semi | `index.db`, the vector mappings, tokenization, BM25, fusion. Native addon so the SIMD scan never touches the JS event loop | Restarts; retrieval degrades to BM25 for ~200 ms |
| **Ingest worker** | 2, pooled | Semi | Hashing, blob writes, chunk assembly, upload to the stateless server lane, progress reporting | Job returns to the queue and is retried |
| **Watcher** | 1 | Semi | Native FS events, debouncing, startup reconciliation | Restarts and performs a full reconcile |
| **Renderer** | 1 | Untrusted | Pixels. `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`. It cannot touch the filesystem, and a renderer compromise is a UI compromise, not a data breach | Reloads; UI state restored from Core |
| **Plugin host** | 1 per active plugin | Untrusted | Plugin code only | Killed on violation |
| **MCP server** | 1 per enabled server | Untrusted | Tool code only | Killed and restarted with backoff |

### 2.3 Why Core is one process and not one per workspace

Tempting to give each workspace its own Core for isolation. Rejected: workspaces must share the
credential vault, the update state, the server connection pool and the job scheduler, and a
process-per-workspace model turns every one of those into a distributed-systems problem on a laptop.

Isolation is instead enforced **inside** Core by the workspace handle
([§4.4](#44-workspace-isolation)), which is the same mechanism `ShinraiHandle` already uses for
`(tenant, product)` today and which has mutation tests proving it. Reusing a proven isolation
primitive beats inventing a second one.

The index workers *are* per-workspace, because they are where the memory is and where a crash is
cheapest.

### 2.4 IPC

**Never a localhost TCP port.** Today's Core BE calls `app.listen(PORT)` with no host argument, so
it binds every interface; on a desktop that means any local process — and on some corporate
networks any machine on the LAN — can reach the user's entire data plane. The desktop must not
inherit this.

| Link | Transport | Authentication |
|---|---|---|
| Renderer ↔ Core | `MessagePort` handed over by Main at window creation | Possession of the port; it cannot be forged or reconnected to |
| Core ↔ workers | `MessagePort` over the utility-process channel | Parentage |
| Core ↔ MCP server | stdio JSON-RPC on the child's pipes | Parentage plus a per-session nonce |
| Core ↔ plugin | `MessagePort` (process host) or host calls (WASM) | Capability handles, not identity |
| External automation | Unix domain socket / Windows named pipe, **opt-in, off by default** | `SO_PEERCRED` / `GetNamedPipeClientProcessId` peer check plus a token |

The RPC contract is **typed, versioned and generated** — a single schema produces the TypeScript
client, the server stubs and the wire validator. Not string channels with `any` payloads, which is
how Electron apps acquire silent protocol drift between a renderer and a main process that ship at
different times.

Three message classes, because they need different semantics:

```ts
// Request/response — must be idempotent, may be retried after a Core restart
type Req<M, P, R> = { kind: "req"; id: string; method: M; params: P; deadline_ms: number };

// Stream — cancellable, backpressured; used for turns, ingest progress, search-as-you-type
type Stream<M, P, E> = { kind: "stream"; id: string; method: M; params: P };
type Cancel = { kind: "cancel"; id: string; reason: "user" | "timeout" | "shutdown" };

// Event — fire and forget, coalesced; used for state invalidation
type Evt<T, P> = { kind: "evt"; topic: T; payload: P; seq: number };
```

Every stream is cancellable and **cancellation propagates all the way through** — to the server
turn, to in-flight MCP tool calls, and to the retrieval that fed them. The architecture review
raised orphaned work as a P1; the desktop is where cancellation originates, so it is designed in
here rather than bolted on.

### 2.5 Threads inside Core

Core is single-threaded JavaScript by default and that is correct for a coordinator — but three
things must never run on its loop:

1. **`better-sqlite3` is synchronous.** A 40 ms query blocks every RPC in flight. Long-running or
   scan-heavy statements move to the index worker; Core keeps only short, indexed transactions.
2. **Crypto.** Key derivation, blob encryption and hashing run on the libuv threadpool via the
   async crypto APIs, never the sync ones.
3. **JSON of any size.** Turn payloads and search results are serialized in the worker that
   produced them and passed as transferable buffers.

`UV_THREADPOOL_SIZE` is set to `min(8, cores)` at boot. On a 4-core laptop the default of 4 is
shared between crypto, fs and DNS, and ingest hashing starves the credential unwrap that the user
is waiting on.

---

## 3. Storage architecture

### 3.1 Three durability classes

The most useful decision in the whole storage design is refusing to put everything in one database.
Data is separated by **what happens if you lose it**, which then determines its backup policy, its
crash-recovery policy, its encryption and its write path.

| Class | Store | If lost | Backed up | Encrypted | Write pattern |
|---|---|---|---|---|---|
| **Precious** | `catalog.db` | Unrecoverable data loss | **Always** | Yes, SQLCipher | Small, frequent, transactional |
| **Precious** | `blobs/` | Unrecoverable | **Always** | Yes, per-blob AEAD | Write-once, content-addressed |
| **Derived** | `index.db`, `vectors/` | Rebuild from blobs, minutes to hours | **Never** | No — contains only derivable content | Bulk, batched, high volume |
| **Disposable** | `cache.db`, `tmp/` | Nothing | Never | No | Churn, TTL-evicted |

The payoff is concrete. Backups are small and fast because they exclude the vector matrices, which
are the bulk of the bytes. Index corruption is a rebuild rather than an incident. And the embedding
model can be upgraded, because "delete every vector and re-derive" is a normal operation rather
than a catastrophe.

The cost is one real constraint: **`catalog.db` and `index.db` must be reconcilable after an
unclean shutdown**, because a crash can leave a document row with no chunks or chunks with no row.
[§20](#20-crash-recovery) specifies the reconciliation.

### 3.2 Directory layout

Platform roots follow OS convention rather than a dotfile in `$HOME`, because backup tools, MDM and
the OS's own file-protection features key on these paths:

- **macOS** `~/Library/Application Support/SHINRAI/`
- **Windows** `%LOCALAPPDATA%\SHINRAI\`
- **Linux** `${XDG_DATA_HOME:-~/.local/share}/shinrai/`

```text
SHINRAI/
├── app.db                        PRECIOUS. Device identity, workspace registry,
│                                 global settings, update state, telemetry queue.
│                                 Never contains workspace content.
├── app.db-wal · app.db-shm
├── device.json                   Device id, install id, app version, schema versions.
│                                 Plaintext by design — diagnosable without keys.
├── keys/
│   ├── device.wrapped            Device key wrapped by the OS keychain entry
│   └── recovery.hint             Non-secret metadata: KDF params, salt, created_at
├── logs/
│   ├── core-2026-07-25.log       Structured JSONL, rotated at 16 MB, kept 7 days
│   ├── index-2026-07-25.log
│   └── redaction.json            Which fields are redacted at what level
├── crash/                        Minidumps + the last 200 log lines. Never auto-sent.
├── plugins/
│   └── <sha256>/                 Content-addressed bundles. Same bytes, one copy.
├── mcp/
│   └── <server-id>/              Installed local MCP servers
├── models/                       Optional local models (offline reranker, ASR)
├── tmp/                          Wiped on every clean start
└── workspaces/
    └── 01J8Z…/                   ULID. Never the user-visible name.
        ├── workspace.json        Manifest: name, icon, schema versions, embedding
        │                         namespace, created_at, last_opened_at, flags
        ├── catalog.db            PRECIOUS · SQLCipher
        ├── catalog.db-wal · -shm
        ├── index.db              DERIVED · plaintext
        ├── cache.db              DISPOSABLE · plaintext
        ├── blobs/
        │   └── sha256/ab/cd/abcd…      Content-addressed, AEAD-encrypted
        ├── vectors/
        │   └── ns-bge-m3-1024-v1/
        │       ├── manifest.json        model, dim, count, dirty ranges
        │       ├── vectors.i8           int8 matrix, mmap, row-aligned
        │       ├── vectors.bin          1-bit signs, mmap, coarse tier
        │       └── vectors.f32          optional exact tier, present under 100k rows
        ├── journal/
        │   └── <ulid>.intent           Multi-store transaction intents
        ├── exports/                     User-initiated exports, staged here
        └── trash/                       Soft-deleted, GC'd after 30 days
```

Two details that matter more than they look:

**Workspace directories are named by ULID, never by the user's chosen name.** Renaming a workspace
must not move a directory, non-ASCII names must not become path problems on three filesystems, and
two workspaces called "Client Work" must be able to coexist.

**`device.json` is deliberately plaintext.** When a user's install is broken and the keychain is
inaccessible, support needs to know the app version and the schema version without decrypting
anything. Everything in it is non-sensitive by construction.

### 3.3 Data ownership

The definitive answer to "who owns what", which is the whole architecture in one table.

| Datum | Owner | Server ever sees it | Server ever stores it |
|---|---|---|---|
| Document bytes | Desktop `blobs/` | Yes, transiently, during ingest | **No** |
| Document metadata, versions | Desktop `catalog.db` | No | No |
| Chunk text | Desktop `index.db` | Yes, transiently, in a prompt or an embed batch | **No** |
| Embeddings | Desktop `vectors/` | Produced there, returned, discarded | **No** |
| Chat transcripts | Desktop `catalog.db` | The reconstructed context of the current turn only | **No** |
| Conversation summaries | Desktop `catalog.db` | As prompt content | No |
| Citations and evidence snapshots | Desktop `catalog.db` | No | No |
| Approvals and moat tokens | Desktop `catalog.db` | No — the moat never leaves the desktop | No |
| OAuth tokens, PATs, IMAP passwords | Desktop, encrypted | **No** | No |
| Projects, workspaces, settings | Desktop | No | No |
| Plugin and MCP grants | Desktop | No | No |
| KV cache blocks | — | — | Ephemeral, zeroized, TTL-bound |
| Prefix cache | — | — | Ephemeral, tenant-salted |
| Model weights | Server | — | Yes — not user data |
| Audit records | Desktop, plus optional enterprise sink | Content-free metadata only | Only in the enterprise sink, by policy |

---

## 4. Workspace runtime

### 4.1 What a workspace is

A workspace is the **unit of isolation, the unit of backup, and the unit of mental context**. It is
not a folder and it is not a project. Concretely it is: one directory, one encryption key, one
catalog, one index, one embedding namespace, one set of credential grants, one set of plugin and
MCP grants.

The workspace replaces `(tenant_id, product)` as the scoping primitive. On the server that pair
distinguished Corporate from Education for one user; on the desktop the user *is* the tenant, so the
axis that remains is the one they actually think in — this client versus that one, work versus
personal, this matter versus that matter. Product separation survives as a **workspace flag**, so
the Edu ⊥ Corp invariant is preserved by the same mechanism that separates any two workspaces, and
the mutation tests carry over.

```mermaid
graph LR
    subgraph WS ["Workspace 01J8Z… · 'Acme M&A'"]
        MAN["workspace.json<br/>manifest"]
        WDK(["Workspace Data Key<br/>unwrapped in Core only"])
        CAT[("catalog.db<br/>docs · chats · approvals<br/>workflows · credentials")]
        IDX[("index.db + vectors/<br/>chunks · FTS · matrices")]
        CSH[("cache.db")]
        BLB[("blobs/ content-addressed")]
        GRANT["grants<br/>plugins · MCP · connectors"]
    end
    HANDLE["WorkspaceHandle<br/><i>the only way in</i>"] --> CAT & IDX & CSH & BLB & GRANT
    WDK -.->|"HKDF"| CAT
    WDK -.->|"HKDF"| BLB
    MAN --> HANDLE
```

### 4.2 The workspace manager

Lives in Core, owns `app.db`'s `workspaces` table, and is the only thing that may open or close one.

```ts
interface WorkspaceManager {
  list(): WorkspaceSummary[];                 // from app.db, no workspace open
  create(spec: WorkspaceSpec): Promise<WorkspaceHandle>;
  open(id: WorkspaceId, opts?: OpenOpts): Promise<WorkspaceHandle>;
  close(id: WorkspaceId, reason: CloseReason): Promise<void>;
  delete(id: WorkspaceId, mode: "trash" | "shred"): Promise<void>;
  export(id: WorkspaceId, target: Path, opts: ExportOpts): Job;
  import(source: Path, opts: ImportOpts): Job;
}
```

At most **three workspaces are open simultaneously** and only **one is active**. Open workspaces
hold an index worker and its mappings; the limit exists because memory does. Opening a fourth
evicts the least-recently-active with a 5-second grace so a rapid switch back is free.

### 4.3 Workspace lifecycle

```mermaid
stateDiagram-v2
    [*] --> Registered: create / import
    Registered --> Opening: open()
    Opening --> Recovering: unclean shutdown detected
    Recovering --> Ready: journal replayed, stores reconciled
    Opening --> Ready: clean
    Opening --> Failed: key unavailable / corrupt / schema too new
    Ready --> Active: focused
    Active --> Ready: another workspace focused
    Ready --> Idle: 10 min untouched
    Idle --> Ready: touched
    Idle --> Suspended: 60 min, or memory pressure
    Suspended --> Opening: touched
    Ready --> Closing: close() / quit
    Closing --> Registered: flushed, checkpointed, keys zeroized
    Failed --> Registered: repaired
    Registered --> [*]: delete
```

**Opening a workspace**, with its time budget — the target is that a warm open feels instant and a
cold open feels like opening a document, not booting a server:

| Phase | Work | Budget |
|---|---|---|
| 1 | Read `workspace.json`; check schema versions against the app | 5 ms |
| 2 | Unwrap the WDK: keychain → device key → WDK. Prompts only if OS auth is required | 40 ms |
| 3 | Open `catalog.db` (SQLCipher), `PRAGMA quick_check`, read the shutdown marker | 60 ms |
| 4 | If unclean: replay `journal/`, reconcile catalog against index, GC orphan blobs | 0–800 ms |
| 5 | Migrate if needed — **snapshot first**, see [§5.4](#54-migrations-the-part-that-must-not-fail) | 0 ms or seconds |
| 6 | Spawn the index worker; it opens `index.db` and `mmap`s the vector files | 80 ms |
| 7 | Restore UI state: last chat, scroll, open documents, draft text | 30 ms |
| 8 | Resume durable jobs; reconnect the watcher; re-establish the server session | async |
| | **Warm, clean, ≤50k chunks** | **≈220 ms** |

The user sees an interactive window at the end of phase 7. Phase 8 is deliberately after the paint,
because reconnecting to Spark must never be on the critical path of reading your own documents.

**Closing** is the inverse and must be crash-equivalent — if closing correctly is the only path to a
consistent store, then every crash corrupts. So: quiesce jobs (checkpoint, do not cancel), flush
pending writes, `PRAGMA wal_checkpoint(TRUNCATE)`, close the index worker, `msync` the mappings,
zeroize the WDK, write the clean-shutdown marker last. **Total budget 300 ms**, and if it exceeds
1.5 s the app force-closes and accepts the recovery path on next open, because a hung quit is worse
than a replayed journal.

**Switching** keeps the previous workspace `Ready` rather than closing it, so the common
back-and-forth is free. **Suspension** releases the index worker and unmaps vectors but keeps the
registry entry warm, which is what makes a fourth workspace cheap.

### 4.4 Workspace isolation

This is the desktop's Edu ⊥ Corp invariant and it is enforced at four layers, deliberately
redundant, because a single-layer isolation claim is one bug from being false:

1. **Filesystem.** Separate directories, mode `0700`.
2. **Cryptography.** Separate WDKs. Even with read access to another workspace's files, its
   `catalog.db` and blobs are unreadable — cross-workspace leakage requires a key compromise, not
   just a path-handling bug.
3. **Process.** A separate index worker per workspace, and it is handed exactly one workspace's
   paths at spawn. It has no way to name another.
4. **Capability.** Every Core API takes a `WorkspaceHandle`. There is no global accessor, no
   ambient "current workspace", and no API that takes a workspace id as a string. This is the
   pattern `ShinraiHandle` already proves.

**Testing is part of the design, not a follow-up.** The existing bidirectional zero-leak mutation
tests port directly: neuter each layer in turn and assert the others still block. An isolation
claim that has not been mutation-tested is an aspiration.

Plugins and MCP servers receive **workspace-scoped capability handles** that are revoked on close.
A plugin granted filesystem access in workspace A cannot read workspace B, because the capability
it holds names a directory and dies with the handle.

### 4.5 Workspace metadata

`workspace.json` is small, human-readable, and the one file that must survive everything else:

```json
{
  "id": "01J8ZQ7R3K9X2V4M6N8P0T5W",
  "name": "Acme M&A",
  "icon": "briefcase", "color": "#2E6F5E",
  "product": "corporate",
  "created_at": "2026-07-25T13:02:11Z",
  "last_opened_at": "2026-07-25T22:41:55Z",
  "schema": { "catalog": 7, "index": 4, "cache": 2 },
  "embedding": { "namespace": "bge-m3-1024-v1", "model": "BAAI/bge-m3", "dim": 1024, "state": "current" },
  "counts": { "documents": 412, "chunks": 38911, "chats": 96 },
  "flags": { "offline_only": false, "backup_enabled": true, "telemetry": "aggregate" },
  "app_version_last_opened": "1.4.2"
}
```

`counts` is a cache for the workspace picker so it can render without opening any database.
`schema` is what lets an older app **refuse** to open a newer workspace instead of corrupting it —
the single most important field in the file.

---

## 5. The local database layer

### 5.1 Engine choices, made

| Decision | Choice | Why |
|---|---|---|
| Engine | **SQLite** | Already the decision of record, and re-validated by deep research for exactly this shape. Embedded, zero-daemon, file-per-unit backup, exact search at this scale |
| Driver | **`better-sqlite3`** in Core; **`rusqlite`** in the index worker | Core keeps the existing proven code path. The worker is native anyway for SIMD, so it gets a native driver and real threads |
| Encryption | **SQLCipher** for `catalog.db` only | Derived and disposable stores hold nothing that is not derivable from encrypted sources |
| Concurrency | **One writer per store, always** | Law 3. Eliminates `SQLITE_BUSY` as a class rather than tuning around it |
| FTS | **FTS5 over a Sudachi `wakati` shadow column** | Exactly today's GBrain design, which is correct and hard-won for Japanese |
| Vectors | **Not in SQLite** — mmap'd matrices beside it | See [§8.3](#83-the-vector-index) |

### 5.2 Pragmas

```sql
PRAGMA journal_mode  = WAL;
PRAGMA synchronous   = FULL;         -- catalog.db. NORMAL for index/cache.
PRAGMA foreign_keys  = ON;
PRAGMA busy_timeout  = 5000;
PRAGMA wal_autocheckpoint = 1000;
PRAGMA mmap_size     = 268435456;    -- 256 MB
PRAGMA temp_store    = MEMORY;
PRAGMA cache_size    = -20000;       -- 20 MB page cache
```

`synchronous = FULL` on `catalog.db` is the one place we knowingly pay for durability. `NORMAL` in
WAL can lose the last transactions on a power cut; on a server with replicas that is a fine trade,
and on a laptop that is the user's last message. The write volume is small — this costs
microseconds on a modern SSD. Derived stores stay on `NORMAL`, where a power-cut loss is a rebuild.

### 5.3 Schema — the load-bearing tables

`catalog.db`, abbreviated to the columns that carry design intent:

```sql
-- Documents are content-addressed and versioned. The blob hash is the identity.
CREATE TABLE documents (
  doc_id        TEXT PRIMARY KEY,          -- ULID
  project_id    TEXT REFERENCES projects(project_id) ON DELETE SET NULL,
  title         TEXT NOT NULL,
  mime          TEXT NOT NULL,
  byte_size     INTEGER NOT NULL,
  blob_hash     TEXT NOT NULL,             -- sha256, -> blobs/sha256/…
  source_kind   TEXT NOT NULL,             -- upload | watched | email | meeting | web
  source_ref    TEXT,                      -- absolute path for watched files
  content_hash  TEXT NOT NULL,             -- post-extraction text hash: re-ingest dedup
  state         TEXT NOT NULL,             -- pending|extracting|chunking|embedding|ready|failed|stale
  ingest_error  TEXT,
  added_at      TEXT NOT NULL,
  indexed_at    TEXT,
  version       INTEGER NOT NULL DEFAULT 1,
  supersedes    TEXT REFERENCES documents(doc_id)
);

-- Turns are append-only. Nothing is ever destroyed by compression.
CREATE TABLE turns (
  turn_id      TEXT PRIMARY KEY,
  chat_id      TEXT NOT NULL REFERENCES chats(chat_id) ON DELETE CASCADE,
  seq          INTEGER NOT NULL,
  role         TEXT NOT NULL,              -- user|assistant|tool|system
  content      TEXT NOT NULL,
  reasoning    TEXT,                       -- retained locally, never re-sent
  tool_calls   TEXT,                       -- JSON
  token_count  INTEGER,
  model        TEXT,
  created_at   TEXT NOT NULL,
  visibility   TEXT NOT NULL DEFAULT 'active',  -- active|compacted|hidden
  UNIQUE (chat_id, seq)
);

-- Evidence is snapshotted at answer time so a citation survives re-chunking.
CREATE TABLE evidence (
  evidence_id  TEXT PRIMARY KEY,
  turn_id      TEXT NOT NULL REFERENCES turns(turn_id) ON DELETE CASCADE,
  doc_id       TEXT NOT NULL,
  doc_version  INTEGER NOT NULL,
  chunk_id     TEXT,                       -- may vanish after re-chunk; the snapshot does not
  quoted_text  TEXT NOT NULL,              -- the exact text shown to the model
  char_start   INTEGER, char_end INTEGER,
  page_start   INTEGER, page_end INTEGER,
  bbox         TEXT,                       -- JSON [x0,y0,x1,y1], PDF points, top-left origin
  rank         INTEGER NOT NULL,
  used_in_answer INTEGER NOT NULL DEFAULT 0
);

-- The durable job store. Replaces the in-memory queue in routes/ingest.ts.
CREATE TABLE jobs (
  job_id       TEXT PRIMARY KEY,
  kind         TEXT NOT NULL,              -- ingest|embed|reindex|backup|export|compact|workflow
  payload      TEXT NOT NULL,              -- JSON
  state        TEXT NOT NULL,              -- queued|leased|running|done|failed|cancelled
  priority     INTEGER NOT NULL DEFAULT 5,
  attempts     INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 5,
  lease_owner  TEXT, lease_until TEXT,     -- crash detection: expired lease -> requeue
  checkpoint   TEXT,                       -- JSON: resume without redoing work
  idem_key     TEXT UNIQUE,                -- exactly-once for side-effecting jobs
  error        TEXT,
  created_at   TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX jobs_runnable ON jobs (state, priority DESC, created_at) WHERE state IN ('queued','leased');

-- Workflows are durable. Closing the laptop must not kill a multi-step task.
CREATE TABLE workflows (
  workflow_id  TEXT PRIMARY KEY,
  chat_id      TEXT, goal TEXT NOT NULL,
  state        TEXT NOT NULL,              -- planning|running|awaiting_approval|paused|done|failed
  graph        TEXT NOT NULL,              -- JSON DAG
  cursor       TEXT,                       -- JSON: completed steps, in-flight, results
  budget       TEXT NOT NULL,              -- JSON: token/GPU-second/tool-call ceilings
  created_at   TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE workflow_steps (
  step_id TEXT PRIMARY KEY,
  workflow_id TEXT NOT NULL REFERENCES workflows(workflow_id) ON DELETE CASCADE,
  depends_on TEXT,                          -- JSON array of step_ids
  kind TEXT NOT NULL, params TEXT NOT NULL,
  state TEXT NOT NULL, result TEXT, error TEXT,
  idem_key TEXT, compensation TEXT,         -- how to undo, if it has external effects
  started_at TEXT, finished_at TEXT
);
```

`index.db`, which is derived and therefore may change shape freely between versions:

```sql
CREATE TABLE chunks (
  rowid        INTEGER PRIMARY KEY,        -- also the vector matrix row. Never reused.
  chunk_id     TEXT NOT NULL UNIQUE,
  doc_id       TEXT NOT NULL,
  doc_version  INTEGER NOT NULL,
  chunk_index  INTEGER NOT NULL,
  evidence_type TEXT NOT NULL,             -- chunk|table
  content      TEXT NOT NULL,
  primary_content TEXT NOT NULL,           -- citation span, sans overlap
  wakati       TEXT NOT NULL,              -- Sudachi mode C
  char_start INTEGER, char_end INTEGER,
  page_start INTEGER, page_end INTEGER,
  bbox TEXT, section_id TEXT, section_path TEXT,
  embed_state  TEXT NOT NULL DEFAULT 'pending'   -- pending|embedded|failed
);
CREATE VIRTUAL TABLE chunks_fts USING fts5(wakati, content='chunks', content_rowid='rowid');
CREATE TABLE embed_ns (
  namespace TEXT PRIMARY KEY, model TEXT NOT NULL, dim INTEGER NOT NULL,
  state TEXT NOT NULL,                     -- current|migrating|retired
  row_count INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
```

Note `rowid` is the vector matrix row index and is **never reused**. Deleted chunks leave a tombstone
row that compaction reclaims; reusing a rowid would silently alias one chunk's text to another's
vector, which is the kind of bug that produces confidently wrong citations and takes a month to find.

### 5.4 Migrations, the part that must not fail

On a server, a bad migration is an incident. On ten thousand laptops with no DBA, no replica and no
rollback, a bad migration is **permanent data loss for real people**. The current
`CREATE TABLE IF NOT EXISTS` plus `ALTER TABLE` in try/catch approach cannot come along.

```mermaid
flowchart TD
    A["Open workspace"] --> B{"schema.catalog<br/>vs app"}
    B -->|"equal"| Z["Proceed"]
    B -->|"workspace newer"| F["REFUSE. 'Update SHINRAI<br/>to open this workspace.'<br/><i>Never downgrade.</i>"]
    B -->|"app newer"| C{"Free disk ≥<br/>2× catalog.db?"}
    C -->|"no"| G["REFUSE with the number<br/>of bytes required"]
    C -->|"yes"| D["Snapshot: VACUUM INTO<br/>catalog.pre-N.db, verify<br/>integrity_check on the copy"]
    D --> E["Run migrations N→N+1…<br/>each in ONE transaction"]
    E -->|"ok"| H["integrity_check<br/>+ invariant assertions"]
    H -->|"pass"| I["Bump manifest, keep the<br/>snapshot for 7 days"]
    H -->|"fail"| J["Restore snapshot,<br/>mark workspace Failed,<br/>report with the diagnostic"]
    E -->|"throw / crash"| J
    I --> Z
```

The rules, all of them non-negotiable:

1. **Forward-only.** No down-migrations. A newer workspace on an older app is refused, never
   downgraded. This single rule prevents the worst version-skew outcome in a fleet.
2. **Snapshot before every migration**, verified before the migration runs. If the disk cannot hold
   the snapshot, the migration does not happen and the user is told exactly how many bytes to free.
3. **One transaction per version step**, so a failure lands on a version boundary.
4. **Invariant assertions after**, not just `integrity_check` — for example, every `evidence` row
   still resolves to a document, no chat has a sequence gap.
5. **Every migration ships with a test that runs it against a corpus of real-shaped databases**
   from every prior version. This is a CI artifact, generated and kept.
6. **`index.db` and `cache.db` are never migrated.** They are dropped and rebuilt. Deriving is
   cheaper than migrating and cannot corrupt.

### 5.5 Compaction, integrity and lifecycle

| Phase | Behaviour |
|---|---|
| **Init** | Create directories `0700`, initialize schema at current version, write the manifest |
| **Startup** | `quick_check`, read the shutdown marker, replay the journal if unclean |
| **Running** | One writer, short transactions, autocheckpoint at 1000 pages |
| **Sleep** | Checkpoint WAL, `msync` mappings, release the page cache. Assume no resume |
| **Resume** | Validate the clock did not jump backwards, revalidate credential leases, re-establish the server session |
| **Shutdown** | Quiesce, flush, `wal_checkpoint(TRUNCATE)`, clean marker last |
| **Crash** | WAL replay by SQLite, then intent-journal replay by Core, then cross-store reconcile |
| **Maintenance** | Weekly when idle and on AC: `PRAGMA optimize`, `incremental_vacuum`, orphan-blob GC, trash GC past 30 days, `integrity_check` monthly |
| **Backup** | Online `VACUUM INTO` a staging copy — never a file copy of a live WAL database. This is exactly what `ops/ws-sqlite-consistent-backup.sh` already does server-side, and it is correct |
| **Restore** | Into a *new* workspace id by default, so restoring never overwrites something that still works |
| **Deletion** | Trash for 30 days, then shred: overwrite key material, unlink, remove the registry row |

---

## 6. Projects, documents and ingestion

### 6.1 Projects are organizational, workspaces are security

A deliberate and load-bearing distinction. **Projects group; workspaces isolate.** A project is a
label with a little structure — a name, a description, member documents, pinned chats, optional
default instructions. Two projects in one workspace share a key, an index and a retrieval space,
and retrieval may cross between them.

The temptation is to make projects a second isolation boundary. Resist it. Two isolation mechanisms
means every future feature must ask which one applies, and the answer will be inconsistent within a
year. If a user needs real separation, they need a workspace, and the UI should say so.

What a project does provide: a **retrieval scope filter** (search this project only), a
**default context contribution** (its instructions enter the prompt), and a **unit of export**.

### 6.2 The document manager

Owns the lifecycle of every document from arrival to deletion. The state machine is explicit
because ingestion is long, failure-prone and partially resumable, and a document stuck in an
unnamed intermediate state is the single most common local-first support ticket.

```mermaid
stateDiagram-v2
    [*] --> Pending: added
    Pending --> Hashing: worker leases
    Hashing --> Duplicate: content_hash exists
    Duplicate --> [*]: link to existing, no re-ingest
    Hashing --> Extracting: new content
    Extracting --> Failed: extraction error
    Extracting --> Chunking
    Chunking --> Embedding
    Embedding --> PartiallyReady: some batches embedded
    PartiallyReady --> Embedding: resume
    Embedding --> Ready
    Ready --> Stale: source file changed / embed namespace retired
    Stale --> Extracting: re-ingest
    Failed --> Extracting: retry
    Ready --> Deleting: user delete
    Deleting --> [*]
```

Three properties of this machine that matter:

**`PartiallyReady` is a first-class state, and documents are searchable from it.** A 2,000-page PDF
should not be invisible for twenty minutes because the last batch has not embedded. Chunks are
inserted and FTS-indexed as they arrive, so BM25 finds them immediately, and dense retrieval covers
them progressively. This turns a batch operation into a streaming one from the user's point of view.

**Deduplication is by `content_hash`, computed post-extraction, not by blob hash.** The same report
saved as PDF and DOCX has two blob hashes and one text hash. Extract once, chunk once, embed once,
and link both documents to the same chunk set. On a shared corporate corpus this is not a marginal
saving.

**`Stale` is reached by two different routes** — the source file changed on disk, or the embedding
namespace was retired — and both resolve through the same re-ingest path, which is why the machine
has one edge rather than two mechanisms.

### 6.3 The ingestion pipeline

The flow the brief asks for, with every component named and located. **Drag a PDF onto the window:**

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant R as Renderer
    participant C as Core
    participant W as Ingest worker
    participant B as Blob store
    participant S as Spark<br/>(stateless)
    participant I as Index worker

    U->>R: drop file.pdf
    R->>C: ingest.begin{path, project}
    C->>C: create doc row (Pending), enqueue job (idem_key = path+mtime+size)
    C-->>R: doc_id, stream handle
    C->>W: lease job
    W->>W: stream-hash sha256 (never load 300 MB into memory)
    W->>C: content check
    alt blob already present
        C-->>R: Duplicate — linked, 0 GPU
    else new
        W->>B: write blobs/sha256/ab/cd/… (AEAD, temp + fsync + rename)
        W->>S: POST /extract  {bytes, hints}
        Note over S: OCR · layout · tables ·<br/>chunking · bboxes.<br/>Zero persistence.
        S-->>W: chunks[] tables[] regions[] sections[] bboxes
        W->>C: content_hash; dedup re-check
        C->>I: insert chunks + wakati + FTS  (transaction per 500)
        I-->>R: PartiallyReady — BM25 live
        loop batches of 64
            W->>S: POST /embed {chunk texts}
            S-->>W: float32[1024] ×64
            W->>I: append to vector matrices, mark embedded
        end
        I->>I: rebuild binary tier if rows > 200k
        C->>C: state = Ready, indexed_at
        C-->>R: Ready
    end
```

Stage by stage, with the ownership question answered for each:

| # | Stage | Runs | Why there | Notes |
|---|---|---|---|---|
| 1 | **Hashing** | Desktop worker | Cheap, and it must happen before anything leaves the machine so duplicates never cost a round trip | Streamed; constant memory regardless of file size |
| 2 | **Blob write** | Desktop | Law 1 | Temp file → `fsync` → atomic rename. Content-addressed, so a partial write is simply an unreferenced temp file |
| 3 | **Extraction / OCR** | **Spark, stateless** | Needs PaddleOCR, a JVM for ODL tables, LibreOffice for office formats, and a GPU. Shipping that on a laptop is a 3 GB install and a support burden | Bytes are transient. Nothing persists server-side |
| 4 | **Chunking** | Spark, in the same call | It is a pure function of the extraction, and splitting the call doubles the payload transfer | Contract unchanged from today's sidecar |
| 5 | **Tokenization (`wakati`)** | Desktop index worker | Sudachi mode C, native. Must match query-time tokenization exactly, and the only way to guarantee that is one implementation in one place | The current split — server tokenizes at index time, server tokenizes at query time — works because both are GBrain; once the query is local, tokenization must be local |
| 6 | **Chunk insert + FTS** | Desktop index worker | Law 1 | Batched 500 per transaction |
| 7 | **Embedding** | **Spark** (compute), **desktop** (storage) | GPU work, no state | Batches of 64. Backpressured |
| 8 | **Vector write** | Desktop | Law 1 | Appended to `vectors.i8` and `vectors.f32`, rowid-aligned |
| 9 | **Index maintenance** | Desktop, background | — | Binary tier rebuild, FTS optimize, compaction |

**The one contract change the desktop needs from the server:** a fused `POST /extract+embed`. Two
separate calls mean the chunk text crosses the network twice — once as extraction output, once as
embedding input — for a 2,000-page document that is hundreds of megabytes of avoidable transfer. A
fused call returns chunks *and* their vectors in one streamed response. This composes existing
stateless services and changes nothing about how they work.

### 6.4 Pacing, because ingest competes with the user

A 2,000-page PDF is roughly 25 minutes of GPU and a sustained upload. It must never make the
machine feel broken. The desktop scheduler ([§17](#17-desktop-scheduler-and-background-workers))
applies four rules:

1. **Yield to interaction.** Any keystroke in the composer or an open chat drops ingest to one
   concurrent batch until 3 seconds of quiet.
2. **Respect the machine.** On battery below 25 %, or above the OS thermal-pressure threshold,
   ingest pauses and says so.
3. **Chunk the upload.** Resumable, so a network blip costs the last chunk rather than the file.
4. **Report honestly.** Pages extracted, chunks embedded, estimated completion, and a working
   pause. A progress bar that lies is worse than no progress bar.

---

## 7. Blob manager, file manager and the watcher

### 7.1 Content addressing, and why it replaces the current scheme

Today: `{blobRoot}/{tenant}/{product}/{fileId}{ext}`, where `fileId` is a server-generated UUID.
That works, and content addressing is strictly better on five axes that all matter more on a
desktop than on a server:

| Property | UUID-named | Content-addressed |
|---|---|---|
| Duplicate storage | Every copy stored | One copy, refcounted |
| Integrity | Unverifiable | The name **is** the checksum |
| Crash safety | Partial write is a valid-looking file | Partial write fails verification and is collected |
| Encryption nonce | Must be stored | Derived from the hash — no nonce reuse possible |
| Backup dedup | None | Free, across versions and across workspaces |

```text
blobs/sha256/ab/cd/abcdef0123…      # two-level fanout: ≤4096 dirs, filesystem-friendly
```

Encryption is AES-256-GCM with the key `HKDF(WDK, "blob", hash)` and nonce `hash[0..12]`. Because
the key is per-blob and derived from content, nonce reuse under a single key is structurally
impossible — an entire class of AEAD misuse is designed out rather than reviewed for.

**Refcounting.** `documents.blob_hash` is the reference. Deleting the last referencing document
moves the blob to `trash/` for 30 days, then unlinks. A weekly GC sweep also collects blobs with no
reference at all, which is how a crash between "blob written" and "row committed" is cleaned up
without any coordination — the write order (blob first, row second) makes the only possible
inconsistency a harmless orphan.

### 7.2 The file manager

Import has two modes and the distinction must be explicit in the UI, because it determines what
happens when the user later moves the file:

- **Copy in** (default). The bytes are ingested into the blob store; the workspace is
  self-contained; the original can be deleted or moved with no effect.
- **Reference** (watched folders). The blob store still holds a copy for retrieval integrity, but
  `source_ref` records the absolute path and the watcher keeps it in sync. Moving the original
  marks the document `Stale` rather than losing it.

Reference mode without a stored copy was considered and rejected: retrieval and citation must keep
working when the network drive is unmounted, and a citation that cannot render its source is a
broken TRUST claim.

### 7.3 The watcher, built on the assumption that watchers lie

Native APIs — `FSEvents`, `ReadDirectoryChangesW`, `inotify` — via a Rust addon rather than a
polling library, because polling a 50,000-file tree costs battery all day.

**The controlling design principle: filesystem watchers miss events.** Queue overflow, network
volumes, sleep, unmount, rename storms, editors that write via atomic-rename. Any watcher-based
system that treats events as complete will silently drift. So:

1. **Events are hints, not truth.** They enqueue a check, which stats the file and compares
   `(mtime, size)` against the recorded pair before doing anything.
2. **Debounce 400 ms per path**, coalescing rename pairs and the write-truncate-write pattern.
3. **Reconciliation is scheduled, not exceptional.** A full scan runs on workspace open, on wake,
   and every 6 hours while open — comparing `(path, mtime, size)` to catalog rows, which on 50,000
   files takes under 2 seconds because it never opens a file.
4. **Content hash is the arbiter.** A changed mtime with an unchanged hash — the usual result of a
   backup tool or a sync client touching files — costs nothing.
5. **Ignore rules by default:** `node_modules`, `.git`, build outputs, anything over 500 MB,
   anything the OS marks as a cloud placeholder that is not materialized. Downloading 40 GB from
   OneDrive because a folder was watched is a real and unforgivable failure mode.
6. **Bounded queue.** Above 10,000 pending events the watcher stops emitting, logs, and schedules a
   full reconcile — which is both cheaper and more correct than draining a storm one event at a time.

---

## 8. Embeddings and the vector index

### 8.1 The embedding manager

The desktop stores embeddings; the server produces them. The manager owns the queue, the batching,
the backpressure and — most importantly — the namespace.

- **Batch 64**, tuned to the server's embed micro-batching rather than to the desktop's convenience.
- **Backpressure**: at most 4 batches in flight, and the ingest worker blocks rather than buffering,
  so a large document cannot consume unbounded heap.
- **Retry** with exponential backoff and jitter; failures mark `chunks.embed_state = 'failed'` and
  are retried by a sweep, so a transient outage does not require re-extraction.
- **Query embeddings are cached** in `cache.db` keyed by `sha256(normalized_query || namespace)`,
  which serves repeat queries in zero round trips and, more importantly, is what makes
  [offline dense search](#18-offline-mode) partially work.

### 8.2 Namespace versioning, which is what makes the model upgradable

The architecture review found this to be the lifecycle nobody had worked through: changing the
embedding model invalidates every vector on every desktop, and re-embedding runs on the server, so
a naive upgrade is a fleet-wide multi-day GPU-saturating re-ingest. **As currently designed, GBrain
cannot upgrade its embedding model at all** — `nsstore.py` engraves `embedding_model` in `meta` and
throws `NsIntegrityError` on mismatch. Fail-closed is the right instinct and a dead end as a plan.

The fix is that vectors live in a **namespace**, not a database, and two namespaces can coexist:

```mermaid
flowchart LR
    subgraph before ["state: current"]
        A["ns-bge-m3-1024-v1<br/><b>current</b><br/>38,911 rows"]
    end
    subgraph during ["state: migrating"]
        B["ns-bge-m3-1024-v1<br/><b>retiring</b> · 38,911"]
        C["ns-newmodel-1024-v1<br/><b>building</b> · 12,004"]
        B -.->|"queries fan out,<br/>results fused"| C
    end
    subgraph after ["state: complete"]
        D["ns-newmodel-1024-v1<br/><b>current</b> · 38,911"]
    end
    before --> during --> after
```

Five rules make this safe:

1. **Coexistence.** `vectors/ns-*/` are separate directories; `embed_ns` tracks each one's state.
   Disk cost during migration is the sum, which is why the int8 tier being 512 MB rather than
   2 GB matters.
2. **Queries fan out during migration** and fuse by RRF. Recall is never worse than the better of
   the two namespaces, so quality does not dip mid-migration.
3. **Re-embedding is lazy plus opportunistic.** A chunk is re-embedded when it is retrieved (a
   handful of vectors, invisible) and otherwise in idle windows on AC power, oldest documents last.
4. **Fleet-wide rate limiting.** The server advertises a migration budget; desktops honour it with
   jittered backoff. A hundred desktops must not decide to re-embed at 09:00 on the same Monday.
5. **The old namespace is retired only when the new one is complete**, and its directory is deleted
   only after one clean run of the retrieval eval against it.

### 8.3 The vector index

Today GBrain answers a query by loading **every** embedding BLOB and calling `np.vstack`. At the
current corpus size that is fine. At a power user's 500,000 chunks it is a 2 GB allocation and scan
**per query**, which is not a tuning problem but an architecture that does not extend.

The desktop uses a three-tier index over memory-mapped matrices, sized as follows for a
1024-dimension model:

| Tier | Layout | Bytes/row | 50k rows | 500k rows | Role |
|---|---|---:|---:|---:|---|
| **0 · binary** | 1 bit/dim, sign | 128 B | *not built* | 64 MB | Coarse Hamming filter. Built above 200k rows |
| **1 · int8** | symmetric, f16 per-row scale | 1 KB | 51 MB | 512 MB | The main SIMD scan. Always mapped |
| **2 · float32** | exact | 4 KB | on disk | on disk | Random-read rescoring of the final candidates only |

Measured against ~8 GB/s of effective single-core streaming bandwidth on a laptop:

| Corpus | Path | Time |
|---|---|---:|
| 50k chunks | int8 scan of 51 MB → f32 rescore top 200 | **≈ 7 ms** |
| 200k chunks | int8 scan of 205 MB → f32 rescore | **≈ 27 ms** |
| 500k chunks | binary scan 64 MB (8 ms) → int8 rescore top 20k (3 ms) → f32 top 500 (2 ms) | **≈ 13 ms** |
| 500k chunks, today's approach | full float32 vstack + scan | **800–2500 ms** |

Note the shape: adding the binary tier makes the 500k case *faster* than the 200k case, which is
why the tier exists and why its threshold is a corpus-size trigger rather than a setting.

Implementation notes that are easy to get wrong:

- **The matrix row is `chunks.rowid`, and rowids are never reused.** Deletion writes a tombstone;
  compaction rewrites the matrix and remaps rowids in one transaction with the index. A reused
  rowid aliases one chunk's text to another's vector and produces a confidently wrong citation.
- **`mmap` with `MADV_RANDOM` for tier 2 and sequential hints for tiers 0 and 1.** Resident cost is
  page-cache, so the OS reclaims it under pressure rather than the app being killed.
- **Vectors are L2-normalized at write**, so cosine is a dot product and the scan is a single fused
  multiply-add loop. This is what the current code does and it is correct.
- **Quantization error is irrelevant** because tier 2 rescoring fixes ordering; the quantized tiers
  only need to get the candidate *set* right, and int8 on normalized vectors does that.
- **Compaction runs when tombstones exceed 20 %**, in the background, on AC power.

---

## 9. Retrieval runtime

### 9.1 The number that should shape this entire section

Measured on `text_reports`: **Recall@5 = 90.3 %, answer accuracy = 31.3 %**. The evidence is found
nine times in ten and the answer is wrong two times in three.

That 59-point gap cannot be closed by better retrieval, because retrieval is already succeeding. It
is a synthesis, grounding and verification gap. So the desktop retrieval runtime is built with an
explicit bias: **the stages after retrieval get first-class treatment, and the stages before it get
only what the evidence supports.** Concretely, that means evidence verification and citation
validation are core components, while query expansion is deliberately restrained — because your own
C1 evaluation measured multi-query as a *regression* (hit@1 0.70 → 0.65) at 8× the latency, on this
corpus, with this reranker.

Building query expansion here because retrieval systems usually have it would be cargo cult against
local measurement.

### 9.2 The pipeline

```mermaid
flowchart TB
    Q["Query + chat context"] --> PLAN["<b>Query planner</b> · local, ~1 ms<br/>parse filters · detect language<br/>decide: expand? scope? k?"]
    PLAN --> EMB["<b>Query embed</b><br/>cache hit → 0 ms<br/>miss → Spark, ~7 ms"]
    PLAN --> TOK["<b>Sudachi wakati</b><br/>local, ~1 ms"]
    TOK --> BM25["<b>BM25</b> · FTS5<br/>top 40"]
    EMB --> DENSE["<b>Dense</b> · tiered scan<br/>top 40"]
    PLAN --> FILT["<b>Metadata filters</b><br/>project · date · type · doc<br/><i>pre-filter, not post</i>"]
    FILT -.-> BM25
    FILT -.-> DENSE
    BM25 --> RRF["<b>RRF fusion</b><br/>k=60 · dense 0.7 · bm25 0.3"]
    DENSE --> RRF
    RRF --> SUFF{"<b>Sufficiency gate</b><br/>score mass · agreement<br/>· coverage"}
    SUFF -->|"weak"| ADAPT["<b>Adaptive round 2</b><br/>expand ONLY here"]
    ADAPT --> RRF
    SUFF -->|"ok"| RANK["<b>Rerank</b> · Spark<br/>bge-reranker · 50 → 12<br/>~180 ms"]
    RANK --> VERIFY["<b>Evidence verification</b><br/>does this chunk answer<br/>the question?"]
    VERIFY --> COMPRESS["<b>Context distillation</b><br/>drop unsupporting spans"]
    COMPRESS --> ASSEMBLE["<b>Prompt assembly</b><br/>token budget · §10"]
    ASSEMBLE --> GEN["Generation · Spark"]
    GEN --> CITE["<b>Citation validation</b><br/>every [n] resolves to a<br/>real span in real evidence"]
    CITE --> STORE["<b>Evidence snapshot</b><br/>→ catalog.db"]
```

### 9.3 The components

**Query planner** — local, sub-millisecond. Extracts inline filters (`in:project`, `before:2026-01`,
`type:pdf`), detects query language to pick the tokenizer path, decides `k`, and decides whether
scope is a project or the workspace. It is deterministic; there is no LLM in the pre-retrieval path,
because a round trip before retrieval doubles perceived latency for a decision this shallow.

**Metadata filters run as pre-filters**, pushed into the SQL for BM25 and into a rowid allowlist for
the dense scan. Post-filtering a top-40 down to three results is the classic filtered-vector-search
bug, and the allowlist is cheap because the scan is already a linear pass.

**Fusion** keeps RRF at `k=60` with weights 0.7 dense / 0.3 BM25 — today's tuned values, carried
over unchanged. Re-tuning them without re-running the eval would discard measured work.

**The sufficiency gate** is the one place adaptivity is justified. Signals: top-score mass, whether
dense and BM25 agree on the head, and whether results cluster in one document when the question
implies several. Weak evidence triggers exactly one more round, with a hard budget. Strong evidence
proceeds immediately, which is the common case and must not be slowed to accommodate the rare one.

**Reranking is a server call** — bge-reranker-v2-m3, ~180 ms for 50 passages, the dominant term in
the retrieval budget. Two things the desktop does about that: it is issued as a **single fused call**
alongside query embedding rather than as a separate round trip, and it is **overlapped with prefix
prefill** so its latency hides behind work the server is doing anyway.

**Evidence verification** is a first-class stage, not an optional flourish. Each surviving chunk is
scored for whether it actually contains an answer to the question, and chunks that are topically
related but non-answering are dropped. On a 90 %-recall corpus this is precisely where the accuracy
gap lives: the model is being handed relevant-looking text that does not contain the answer, and it
answers anyway.

**Citation validation runs after generation.** Every `[n]` must resolve to a real evidence item, and
the claim it supports must be entailed by that item. Unresolvable citations are surfaced to the user
as unverified rather than silently rendered. This is the desktop's half of the TRUST claim, and it
is the reason the [evidence snapshot](#53-schema-the-load-bearing-tables) stores the quoted text —
a citation must remain checkable after the document is re-chunked.

### 9.4 Latency budget

| Stage | Cold | Warm | Notes |
|---|---:|---:|---|
| Plan + tokenize | 2 ms | 2 ms | Local |
| Query embed | 9 ms | **0 ms** | Cache hit is common in a conversation |
| BM25 top-40 | 6 ms | 4 ms | FTS5, page cache |
| Dense top-40 | 13 ms | 13 ms | 500k chunks, tiered |
| Fusion + filters | 2 ms | 2 ms | |
| Rerank 50 | 180 ms | 180 ms | Server; **overlapped with prefill** |
| Verification | 40 ms | 40 ms | Server, batched with rerank |
| Assembly | 4 ms | 4 ms | Local |
| **Local total** | **27 ms** | **25 ms** | Everything not requiring the server |
| **Wall clock, overlapped** | **≈ 200 ms** | **≈ 195 ms** | |

The local portion is 25 ms, which is the entire point of local-first retrieval: **search feels
instant even when generation does not.** Search-as-you-type over BM25 alone is 4 ms and can run on
every keystroke.

### 9.5 Retrieval scheduling

Retrieval competes with ingest for the same disk and cores, so it is scheduled rather than
best-effort:

- **Interactive retrieval preempts ingest** — the index worker maintains two queues, and the
  interactive one is never behind a bulk operation.
- **Search-as-you-type is debounced 120 ms and cancellable**, and an in-flight scan is aborted at
  the next row-block boundary when a newer query arrives.
- **One dense scan at a time per workspace**, because two concurrent scans on a laptop are
  cache-thrash, not parallelism.
- **Server-bound stages carry a 2.5 s deadline**, past which the desktop returns fusion-ranked
  results without rerank. Degraded ordering beats a spinner.

### 9.6 Offline behaviour

| Capability | Online | Offline |
|---|---|---|
| BM25 | Yes | **Yes** — fully local |
| Dense, cached query | Yes | **Yes** — the vectors are local and so is the query embedding |
| Dense, novel query | Yes | No — degrades to BM25, and the UI says so |
| Fusion | Yes | Yes, when dense is available |
| Rerank | Yes | No — RRF order is used |
| Verification | Yes | No |
| Citation rendering | Yes | **Yes** — evidence snapshots are local |

That the local corpus remains fully searchable by BM25 with no server is the strongest single
argument for this architecture, and it should be visible in the product rather than merely true.

---

## 10. Context engine and prompt builder

### 10.1 The context engine owns the window

Every component wants space in the prompt: the persona, tool schemas, project instructions, pinned
documents, the conversation summary, recent turns, retrieved evidence, the user's question, and a
reserve for the answer. Without one owner, this is negotiated implicitly by whichever code path
appends last, and the failure mode is a truncated system prompt or an answer cut off mid-sentence.

The architecture review flagged this as a missing manager. Here it is a single component with a
deterministic algorithm.

```mermaid
flowchart TB
    subgraph inputs ["Candidate content"]
        P["Persona / system"]
        T["Tool schemas"]
        PI["Project instructions"]
        PIN["Pinned documents"]
        SUM["Conversation summary"]
        H["Recent turns"]
        E["Retrieved evidence"]
        Q["User query"]
    end
    subgraph engine ["Context engine"]
        BUD["<b>Budget</b><br/>window − output reserve"]
        FIT["<b>Fit</b><br/>required → elastic → optional"]
        DROP["<b>Drop ladder</b><br/>deterministic order"]
        ORD["<b>Order for cache</b><br/>stable prefix first"]
    end
    inputs --> BUD --> FIT --> DROP --> ORD --> OUT["Assembled prompt<br/>+ block hashes"]
```

**The budget.** `available = context_window − output_reserve − safety`, where `output_reserve` is
the declared `max_tokens` for this turn and is **never** encroached. Running out of room for the
answer is the one failure the engine must make impossible.

**The three classes.** Content is `required`, `elastic` or `optional`:

| Class | Members | Behaviour |
|---|---|---|
| **Required** | Persona, the user's query, the immediately preceding assistant turn | Never dropped. If these alone exceed the budget, the turn is refused with a clear error rather than silently mangled |
| **Elastic** | Retrieved evidence, recent turns, pinned documents | Shrink by a declared ladder |
| **Optional** | Tool schemas for unused toolsets, project instructions on a follow-up turn, low-ranked evidence | Dropped first, whole |

**The drop ladder**, applied in strict order until the content fits:

1. Tool schemas for toolsets not used in the last 5 turns.
2. Evidence ranked below the verification threshold.
3. Evidence beyond the top 8, lowest rank first.
4. Turns beyond the most recent 6, oldest first — replaced by extending the summary.
5. Pinned document bodies, downgraded to titles plus one-line abstracts.
6. Project instructions, downgraded to the first paragraph.
7. Refuse the turn. Never truncate mid-structure.

Deterministic, inspectable, and the same for every caller. The UI can show exactly what was dropped
and why, which turns "the model ignored my document" from a mystery into a visible fact.

### 10.2 The prompt builder, and why order is a performance decision

Assembly order is usually treated as cosmetic. It is not: **the server's prefix cache matches on
leading tokens, so anything volatile placed early invalidates everything after it.** Putting a
timestamp at the top of a system prompt costs a full re-prefill on every single turn.

The fixed order, most stable first:

```text
1  Persona / system prompt          stable for the model version
2  Tool schemas                     stable while the toolset is unchanged
3  Project instructions             stable while the project is unchanged
4  Pinned documents                 stable while pins are unchanged
   ── prefix boundary ── everything above is cacheable across turns
5  Conversation summary             changes every ~6 turns
6  Turn history                     grows by 2 per turn, append-only
7  Retrieved evidence               changes every turn
8  User query                       changes every turn
```

Steps 1–4 are the cache prefix. Steps 5–6 are append-only, so they extend a cached prefix rather
than invalidating it. Only 7–8 are genuinely new per turn, which is exactly what delta resume
exploits.

Two rules enforce this: **no timestamps, request ids or randomized ordering in the prefix**, and
**evidence goes after history, never before it**, even though putting evidence adjacent to the
question reads more naturally — the token cost of the alternative is a full re-prefill each turn.

### 10.3 Token counting

The desktop must count tokens **exactly** as the server does, or the budget is a guess and the
truncation ladder fires at the wrong point. So the app bundles the model's SentencePiece tokenizer
(≈4 MB), version-locked to the model in the manifest and validated at startup by tokenizing a
fixture and comparing against a recorded digest. A tokenizer mismatch is a startup error, not a
runtime surprise.

Counts are cached per turn on `turns.token_count`, so reconstructing a long conversation's budget
is arithmetic rather than re-tokenization.

---

## 11. Conversation runtime

### 11.1 One conversation store

`catalog.db` is the sole owner of conversations. The current dual-store arrangement — `chat_turns`
in Core BE and Hermes `state.db` — is resolved by removing the second, which is a substantial part
of the argument in [§16](#16-agent-runtime-and-the-workflow-engine).

Turns are **append-only and never destroyed**. Compression marks them `visibility = 'compacted'`;
they remain in the database, remain full-text searchable, and can be expanded by the user. This is
a genuine advantage of owning your own state that is worth being explicit about: **server-side
context compression is lossy and irreversible, while desktop-side compression is a view.** The
model sees a summary; the user still has every word.

### 11.2 Chat lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant R as Renderer
    participant C as Core
    participant I as Index worker
    participant S as Spark

    Note over U,S: Reopening a six-month-old conversation
    U->>R: open chat
    R->>C: chat.load{chat_id, page: last 50}
    C->>C: SELECT turns … ORDER BY seq DESC LIMIT 50
    C-->>R: turns + evidence + citations
    Note over R: rendered in ≈30 ms.<br/>No server involved.<br/>Works fully offline.

    Note over U,S: Continuing it
    U->>R: new message
    R->>C: turn.begin{chat_id, text}
    C->>C: persist user turn (durable BEFORE any network)
    C->>C: assemble context (§10)
    C->>I: retrieve(query, scope)
    I-->>C: evidence, ~25 ms local
    C->>C: tokenize → 512-token blocks → salted hash chain
    C->>S: turn.start{block_hashes[], suffix_tokens, evidence, params}
    S-->>C: warm_prefix_blocks = k
    alt k > 0
        C->>S: send blocks k+1…n only
        Note over S: prefill only the delta
    else k = 0
        C->>S: send all blocks
        Note over S: full prefill
    end
    S-->>C: stream deltas
    C->>C: append to turn_parts every 400 ms (crash-safe partial answer)
    C-->>R: stream
    S-->>C: done
    C->>C: finalize turn, validate citations, snapshot evidence
    C->>C: if turns since summary ≥ 6 → enqueue summarize job
```

The property worth naming: **steps 1–4 have no server in them.** Reading, searching and browsing
your own conversations never touches the network. Only continuing one does.

### 11.3 Session reconstruction

There is no session to restore, which is the point. A "session" on the server is a warm KV cache; if
it is gone, the desktop rebuilds context from `catalog.db` and the server prefills again. Correctness
never depends on server state — only latency does.

Reconstruction inputs, in assembly order: the persona for this workspace and product; the current
tool set; project instructions; the latest summary row; turns after that summary with
`visibility = 'active'`; freshly retrieved evidence for the new query. **Evidence is re-retrieved,
not replayed**, because the corpus may have changed since the last turn; the old evidence remains
attached to the old turns for citation rendering, which is what the snapshot is for.

### 11.4 Delta resume

The re-prefill tax is the sharpest cost of statelessness: a 200k-token context costs 50–100 seconds
of prefill, and paying that on every turn is unusable. Delta resume is the desktop's half of the
protocol defined in [GPU OS §21.3](spark-gpu-os.md#213-the-re-prefill-tax-and-the-missing-delta-resume-protocol).

```text
block_size = 512 tokens                      # aligned to the server's KV block
salt       = HKDF(WDK, "prefix-salt-v1")     # per workspace. Never leaves the desktop.
h[0]       = H(salt)
h[i]       = H(h[i-1] || tokens(block_i))    # chain: h[i] identifies the whole prefix to block i
```

The desktop sends `h[1..n]`. The server answers with the largest `k` for which it still holds
`h[k]`, and the desktop transmits only blocks `k+1..n`.

Three properties fall out of the salt:

- **Cross-workspace probing is impossible.** The same document in two workspaces produces different
  hashes, so a cache hit can never reveal that another workspace holds the same content.
- **The server learns nothing from a hash.** It is an opaque key over salted content.
- **The desktop never sends text for a matched block**, so the bandwidth saving matches the
  compute saving.

Delta resume is an optimization, never a dependency. `k = 0` is always valid and always correct;
the only cost is time.

### 11.5 Compression and summarization

Two mechanisms, deliberately distinct:

**Rolling summarization** — every 6 new turns, a background job produces a summary plus extracted
key facts, using the fast lane. Carried over from `BE/src/lib/memory.ts`, which already does this.
Summaries are versioned and cumulative: summary *n* summarizes the previous summary plus the new
turns, so the cost per summary is constant rather than growing with the conversation.

**Compaction** — when assembled history exceeds its elastic share, older turns are marked
`compacted` and represented by the summary. Non-destructive, reversible, and visible in the UI as a
"12 earlier messages" affordance that expands.

Both are jobs in the durable queue, so a crash mid-summarization loses nothing and retries.

### 11.6 Reconnection

Three independent reconnections, deliberately not coupled — a failure in one must not cascade:

| Reconnect | Trigger | Behaviour |
|---|---|---|
| **Server** | Network return, wake, token refresh | Exponential backoff with jitter, capped at 30 s. An in-flight turn resumes by idempotency key: the desktop re-sends `turn.start` with the same key and either attaches to the still-running generation or restarts it. **Never two generations for one turn** |
| **Agent** | Workflow resumption after restart | The workflow cursor in `catalog.db` is authoritative. Completed steps are not re-run; the in-flight step is re-run only if it declared itself idempotent, and otherwise surfaced to the user for a decision |
| **MCP** | Server process exit, workspace reopen | Restart with backoff, re-handshake capabilities, and **re-verify the tool description hashes**. A description that changed while disconnected requires re-approval before any call — this is the rug-pull defence from the review, and reconnection is exactly when it would otherwise be bypassed |

Partial answers survive. `turn_parts` is flushed every 400 ms during streaming, so a crash mid-answer
reopens with the text that had arrived, marked incomplete, with a retry affordance.

---

## 12. Cache hierarchy

One manager owns every cache and one budget covers them all, because independently-sized caches on
a laptop compete for the same page cache and the user's disk.

| Cache | Store | Key | Size | TTL | Invalidated by | Notes |
|---|---|---|---:|---|---|---|
| **Query embedding** | `cache.db` | `sha256(norm_query ‖ ns)` | 20 MB | 30 d | Namespace change | The highest-value cache: zero round trips and it is what makes offline dense search possible |
| **Retrieval result** | `cache.db` | `sha256(query ‖ filters ‖ index_epoch)` | 40 MB | 1 h | Any index write bumps `index_epoch` | Makes re-asking and back-navigation instant |
| **Prefix block hashes** | `cache.db` | `chat_id ‖ block_index` | 5 MB | Session | Any history edit | Avoids re-tokenizing the whole conversation each turn |
| **Rerank result** | `cache.db` | `sha256(query ‖ candidate ids)` | 20 MB | 1 h | Index epoch | Saves the 180 ms stage on repeat queries |
| **Extraction receipt** | `catalog.db` | `content_hash` | tiny | ∞ | Never | Not the OCR text — a *receipt* proving this content was extracted, so re-adding the same file skips the server entirely |
| **Thumbnail / page render** | `cache.db` + files | `blob_hash ‖ page ‖ dpi` | 200 MB | LRU | Document version | Citation highlighting needs page images |
| **Vision description** | `cache.db` | `sha256(image bytes)` | 20 MB | 90 d | Never | Image understanding is expensive and deterministic enough to cache |
| **Tokenizer counts** | `catalog.db` | `turn_id` | tiny | ∞ | Model change | Column, not a cache table |
| **Model response** | — | — | — | — | — | **Deliberately not cached.** Nondeterministic, and a stale answer to a changed corpus is worse than a slow one |

**Total disk budget 400 MB per workspace**, enforced by the cache manager with LRU eviction across
all cache classes rather than per-cache — so the cache that is actually being used gets the space.

**The privacy question resolves differently here than on the server.** OCR and embedding caches on
the *server* are a cross-tenant inference channel, which is why the review recommended three modes
there. On the *desktop* the cache is inside the user's own encrypted workspace, so there is no
inference channel and caching is unambiguously good. Caches live where the data already is.

---

## 13. Plugin runtime

### 13.1 Two tiers, because one sandbox cannot serve both needs

A plugin that reformats citations and a plugin that talks to a company's ticketing system have
nothing in common except the word. Forcing both into one isolation model gives you either a sandbox
too weak for the first or too restrictive for the second.

| Tier | Isolation | For | Capabilities |
|---|---|---|---|
| **Compute** | **WASM** (Wasmtime), no WASI by default, fuel-metered, memory-capped | Transforms, formatters, renderers, custom chunkers, scoring functions | Host functions only. No filesystem, no network, no clock, no randomness unless granted |
| **Integration** | **Sandboxed child process** — `seatbelt` on macOS, AppContainer + job object on Windows, `bwrap` + seccomp on Linux | Connectors, external systems, anything needing sockets or real I/O | Explicit, per-plugin, revocable |

WASM is the default and the docs push authors toward it, because a fuel-metered WASM module cannot
hang the app, cannot exfiltrate, and cannot survive a kill. An integration plugin is an explicit
escalation the user approves with a clear description of what it can reach.

```mermaid
graph TB
    CORE["<b>Core</b><br/>capability broker · policy"]
    subgraph wasm ["Compute tier"]
        W1["WASM module<br/>fuel 10M · mem 64 MB<br/>no WASI"]
    end
    subgraph proc ["Integration tier"]
        P1["Child process<br/>OS sandbox profile<br/>net allowlist · fs allowlist"]
    end
    CORE -->|"host fns:<br/>log · read granted<br/>chunk · emit"| W1
    CORE <-->|"MessagePort<br/>capability handles"| P1
    W1 -.->|"cannot reach"| FS[("filesystem")]
    P1 -->|"only granted paths"| FS
    CORE -->|"revoke on<br/>workspace close"| P1
```

### 13.2 The manifest and the permission model

Permissions are **capabilities, not identity**. A plugin does not "have filesystem access"; it holds
a handle to one directory, issued by Core, scoped to one workspace, and revoked when that workspace
closes. There is no ambient authority to escalate.

```yaml
id: com.acme.contract-linter
version: 2.1.0
tier: compute                       # compute | integration
sha256: 9f2c…                       # the bundle hash; the install directory name
signature: …                        # publisher signature, verified before load
capabilities:
  documents.read: { scope: project }        # not "all documents"
  ui.panel: { slot: sidebar }
  net.fetch: { hosts: [api.acme.com] }      # integration tier only; exact hosts
hooks: [document.indexed, chat.turn.completed]
resources: { memory_mb: 64, fuel: 10_000_000, timeout_ms: 5000 }
```

Rules that are not negotiable:

- **Signature verified before load**, and the bundle directory is its own hash, so tampering
  changes the path.
- **A version bump that widens capabilities requires re-approval**, showing a diff of what changed.
  Silent capability growth across an auto-update is how plugin ecosystems become malware
  distribution channels.
- **`net.fetch` names exact hosts.** No wildcards, ever.
- **No plugin gets credentials.** A plugin that needs to call an authenticated API asks Core to make
  the call through a connector; Core holds the token and the plugin never sees it.
- **Resource limits are enforced, not advisory.** Exceeding fuel, memory or wall-clock kills the
  plugin and shows the user which one misbehaved.

### 13.3 Plugin lifecycle

```mermaid
stateDiagram-v2
    [*] --> Discovered: registry / sideload
    Discovered --> Verifying: install
    Verifying --> Rejected: bad signature / unknown publisher
    Verifying --> AwaitingConsent: capabilities shown
    AwaitingConsent --> Installed: user approves
    Installed --> Loading: workspace opens & plugin enabled
    Loading --> Active
    Active --> Suspended: idle 10 min (compute tier unloads)
    Suspended --> Active: hook fires
    Active --> Failed: crash / limit exceeded / violation
    Failed --> Active: manual retry (3 strikes → auto-disable)
    Active --> Updating: new version
    Updating --> AwaitingConsent: capabilities widened
    Updating --> Active: capabilities unchanged or narrowed
    Active --> Unloading: workspace closes
    Unloading --> Installed
    Installed --> [*]: uninstall (data purged, grants revoked)
```

Plugin data lives in `catalog.db` under a plugin-scoped table prefix and is deleted on uninstall.
A plugin that wants its data to survive uninstall must export it, like any other application.

---

## 14. MCP runtime

### 14.1 Three planes

```mermaid
graph TB
    subgraph desk ["DESKTOP"]
        AG["Agent orchestrator"]
        BRK["<b>MCP Broker</b><br/>registry · policy engine<br/>sessions · audit"]
        subgraph local ["Local MCP servers · child processes"]
            FSS["filesystem"]
            WSS["workspace"]
            GIT["git"]
            RET["retrieval"]
            CTX["context"]
            CAL["calendar"]
            EML["email"]
            PLG["plugin-bridge"]
        end
    end
    subgraph spark ["SPARK"]
        RMCP["Remote MCP services<br/>compute-only tools"]
    end
    subgraph ext ["EXTERNAL"]
        THIRD["Third-party MCP<br/>SaaS endpoints"]
    end
    AG <--> BRK
    BRK <-->|"stdio JSON-RPC"| local
    BRK -->|"gRPC, allowlisted"| RMCP
    BRK -->|"policy-gated,<br/>never with tenant data<br/>unless explicitly granted"| THIRD

    classDef d fill:#0b3d2e,stroke:#1f8a5f,color:#eaf7f0
    classDef s fill:#1f2a44,stroke:#4a6fa5,color:#e8eefc
    classDef e fill:#4a1f1f,stroke:#a55050,color:#fbeaea
    class AG,BRK,FSS,WSS,GIT,RET,CTX,CAL,EML,PLG d
    class RMCP s
    class THIRD e
```

**The broker is the only thing that speaks to any MCP server.** Not the agent, not the model, not a
plugin. Every call passes the policy engine, is audited, and is attributed to a workspace and a
workflow.

### 14.2 The local servers

| Server | Tools | Capability scope | Notes |
|---|---|---|---|
| **filesystem** | `read_file`, `list_dir`, `search_files`, `stat` | Explicitly granted roots only | Write is a separate, rarely-granted capability. Never the whole home directory |
| **workspace** | `list_documents`, `get_document`, `get_chat`, `list_projects` | Current workspace | The agent's window onto structured local state |
| **git** | `status`, `log`, `diff`, `show`, `blame` | Granted repos | **Read-only.** Committing is a moat action, not a tool call |
| **retrieval** | `search`, `search_project`, `get_chunk`, `get_neighbors` | Current workspace | Exposes [§9](#9-retrieval-runtime) as tools so the agent can do multi-hop retrieval |
| **context** | `get_summary`, `get_recent_turns`, `get_pinned`, `budget_report` | Current chat | Lets the agent reason about its own context, including why something was dropped |
| **calendar** | `list_events`, `find_free`, `get_event` | Connected accounts | Reads are direct; **writes mint a moat draft** |
| **email** | `search`, `get_thread`, `get_message` | Connected accounts | Same: reads direct, sends via the moat |
| **plugin-bridge** | Dynamic, from plugin manifests | Per plugin | One MCP surface for all plugin-provided tools, so plugins do not each need to implement MCP |

### 14.3 How a model on the server calls a tool on the desktop

The question the three-plane picture raises, and the flow that makes the whole design coherent:

```mermaid
sequenceDiagram
    autonumber
    participant S as Spark<br/>(model)
    participant C as Core
    participant B as MCP Broker
    participant T as Local MCP server

    Note over C,S: Desktop sent tool SCHEMAS in the prompt.<br/>The server has no ability to invoke anything.
    S-->>C: stream: tool_call{name, args, call_id}
    C->>C: pause generation, do not stream further
    C->>B: dispatch(workspace, workflow, call)
    B->>B: policy: enabled? granted? description hash matches?<br/>rate limit? egress allowed? budget left?
    alt denied
        B-->>C: error{reason}
        C->>S: tool_result{call_id, error}
    else allowed
        B->>T: JSON-RPC call, deadline, cancellation token
        T-->>B: result
        B->>B: cap size · redact · mark UNTRUSTED · audit
        B-->>C: result
        C->>C: append to context; extend prefix hash chain
        C->>S: tool_result{call_id, content} + continue
    end
    S-->>C: resume streaming
```

Four properties this establishes:

1. **The server cannot invoke anything.** It emits an intent; the desktop decides. A compromised or
   misbehaving server can request but never act.
2. **The desktop is the enforcement point** for permissions, rate limits and egress.
3. **Tool results are content the desktop chose to send**, which keeps Law 1 intact.
4. **Results are fenced as UNTRUSTED** before entering the prompt, using the same mechanism as web
   content. A tool that returns text containing instructions is an injection vector, and this is
   where it is contained.

### 14.4 Policy, sessions, and the details that bite

**Result size cap: 256 KB per call**, truncated with an explicit marker the model can see. Uncapped
results blow both the context window and the memory budget, and the review rated this P0.

**Idempotency.** Every call carries `idem_key = H(workflow_id ‖ step_id ‖ tool ‖ canonical(args))`.
A retry within the dedup window attaches to the original result and never re-executes. This is what
makes agent retry safe for tools with side effects.

**Description pinning.** Tool descriptions are hashed at approval and re-verified on every
handshake. The model reads descriptions as instructions, so a server that changes a description
after approval is a rug-pull; the desktop treats a hash change as a revocation requiring
re-approval, and shows the diff.

**Capability negotiation.** Protocol version is exchanged at session start. Incompatible peers are
refused with a clear message rather than failing on the first unusual call.

**Sessions** are workspace-scoped and die with the workspace. A server process may be reused across
sessions, but its session state is discarded, and it is restarted outright if it has been idle for
30 minutes.

**Streaming.** Servers may declare streaming support; results arrive incrementally so a long tool
call shows progress. The desktop caps total streamed size at the same 256 KB.

**Cost accounting.** Every call records wall-clock, CPU and any GPU-seconds it induced against the
workflow budget, which is what makes [§16](#16-agent-runtime-and-the-workflow-engine)'s budget
enforcement possible rather than notional.

---

## 15. Approval runtime and the MOAT

### 15.1 The moat never leaves the desktop

This is the product's defining guarantee: the AI drafts, and a human approves before anything
sends. Under local-first it becomes strictly stronger, because **the signing key never exists on
any server.** An attacker with total control of the Spark box cannot mint an approval token,
because the key is on a laptop in a keychain.

```mermaid
sequenceDiagram
    autonumber
    participant M as Model (Spark)
    participant C as Core
    participant DB as catalog.db
    participant U as User
    participant X as Executor (local)

    M-->>C: tool_call: send_email{to, subject, body}
    C->>C: recognize a MOAT action kind
    C->>C: mint token — HMAC over canonical JSON<br/>key = HKDF(WDK, "moat-sign-v1")
    C->>C: self-verify the token it just minted
    C->>DB: INSERT approval (pending, token byte-intact)
    C-->>M: tool_result: "draft created, awaiting approval"
    C-->>U: approval card — recipient, subject, body, consequence
    U->>C: approve  (or reject)
    C->>DB: CAS pending → approving  (one-shot; a second attempt gets 409)
    C->>C: VERIFY the stored token. Never re-sign.
    C->>C: cross-check workspace + product + action kind
    C->>X: dispatch to the sole executor
    X-->>C: sent
    C->>DB: approved, result recorded, audit row
```

Every invariant survives the port and several are strengthened:

- **The 10-member frozen `ApprovalActionKind` union does not widen.**
- **Tokens are stored byte-intact**; the signature is the only authorization.
- **Verify, never re-sign** on the approve path.
- **One-shot CAS** so a double-click cannot send twice.
- **HMAC byte-parity** is preserved — the canonical JSON and signing algorithm are unchanged, and
  the existing 20/20 parity suite plus the 6/6 save-generator tests remain the gate.

### 15.2 What changes, and the one risk it carries

Minting moves from the Python agent tools into the Core process in TypeScript. This is not a
rewrite of the moat: `BE/src/lib/moat.ts` already implements the identical algorithm and is already
proven byte-identical to the Python signer. What changes is **which** of the two proven
implementations mints.

The risk is that the parity suite is the only thing standing between this and a subtle divergence.
Mitigation, and it is cheap: the parity suite runs in desktop CI on every commit, with the Python
signer retained purely as the oracle. Deleting the Python side would remove the check that makes
the change safe.

**The key changes too**, and this is the fix for the defect in [§1.4](#14-two-defects-inherited-from-the-current-code-fixed-here):

```text
WDK  ─HKDF("moat-sign-v1")──→  moat signing key
WDK  ─HKDF("cred-enc-v1")──→   credential encryption key
```

Two labels, two independent keys, neither derivable from the other. Rotating the signing key no
longer destroys every stored OAuth token — which today it would.

### 15.3 Executors are local

Every executor — Gmail send, Calendar write, IMAP send, file write, record write — runs in Core on
the desktop, using credentials that are decrypted in Core and never transit the server. The server
proposes; the desktop disposes, and it disposes using its own hands.

---

## 16. Agent runtime and the workflow engine

### 16.1 Retiring vendored Hermes on the desktop

The most consequential recommendation in this document, so the argument is laid out rather than
asserted.

**What Hermes costs on a desktop:**

| Cost | Detail |
|---|---|
| Five Python processes | `~/.shinrai/runtime/{corporate, education, corporate-fast, education-fast, factory}` — on a server that is fine; on a laptop it is hundreds of megabytes and five supervision problems |
| A second conversation store | `state.db` schema v15 duplicates `chat_turns`, with no reconciliation. [§1.4](#14-two-defects-inherited-from-the-current-code-fixed-here) |
| A large strip list | The stateless-compute analysis already enumerates the subsystems that must be disabled — cron, kanban, gateway platforms, memory plugins, curator, delegation — because they open egress or persist state. Shipping a framework and disabling most of it is a maintenance liability |
| A Python runtime in the bundle | Interpreter, dependencies, and a native-module story on three platforms |
| Impedance mismatch | Hermes owns the conversation loop, but under local-first the desktop must own it, because the desktop owns the transcript, the context budget, the retrieval and the tool policy |
| Its own docs say so | `delegate_task` is explicitly synchronous and not durable, and recommends cron for anything outliving a turn. ADR-0002 requires durable workflows. These cannot both be satisfied by keeping it |

**What replaces it:** a TypeScript orchestrator in Core. The loop itself is not the hard part —
it is roughly the shape already implemented in `agentRuntime.ts`. The hard parts are context
assembly, tool policy and durability, and all three must be desktop-owned regardless of what runs
the loop.

**What is preserved:** the persona mesh (personas are data, not code), the toolset-per-product
gating, the moat integration, the SSE frame contract the frontend already speaks, and the read-tool
pattern. This is a change of host, not of behaviour.

**What is honestly lost:** Hermes's breadth — skills, cron, the plugin ecosystem, gateway platforms.
None of it is reachable in the shipped product today, because it is all on the strip list.

**Sequencing matters.** This is the highest-risk item in the plan and it should ship behind a flag
with both paths runnable during the desktop beta, with agreement equivalence tested on a fixed
transcript corpus.

### 16.2 The orchestrator

```mermaid
graph TB
    subgraph orch ["Agent orchestrator · Core"]
        PLAN["<b>Planner</b><br/>goal → DAG<br/>fast lane, one JSON call"]
        SEL["<b>Tool selector</b><br/>retrieval over tool descriptions<br/>subset the schemas"]
        EXEC["<b>Executor</b><br/>topological · parallel branches<br/>concurrency cap 3"]
        RETRY["<b>Retry engine</b><br/>classify · backoff · idempotency"]
        VER["<b>Verifier</b><br/>grounded faithfulness<br/><i>eval-gated</i>"]
        BUD["<b>Budget</b><br/>tokens · GPU-s · tool calls<br/>· wall clock"]
    end
    STORE[("workflows<br/>workflow_steps<br/>catalog.db")]
    PLAN --> STORE
    EXEC <--> STORE
    EXEC --> RETRY --> EXEC
    EXEC --> VER
    BUD -.->|"halt on breach"| EXEC
    SEL --> EXEC
```

**Planner.** One structured call on the fast lane produces a DAG. `response_format: json_object` is
mandatory — without it the 26B deliberates indefinitely, which is a recorded, expensive lesson.
Single-step goals skip planning entirely; most turns are single-step and must not pay for a planner.

**Tool selection.** With a large MCP registry, tool schemas dominate the prompt and selection
accuracy falls. The selector runs retrieval over tool descriptions and includes only the plausible
subset, which costs 3 ms locally and saves thousands of tokens.

**Executor.** Topological order with parallel independent branches, capped at 3 concurrent. Every
step transition is a `catalog.db` write before the effect, so the store always leads reality — the
ordering that makes recovery decidable.

**Retry engine.** Failures are classified: transient (backoff and retry), permanent (fail the
branch), or ambiguous (surface to the user). Retries reuse the step's idempotency key, so a
side-effecting step never executes twice.

**Verifier.** Deliberately conditional. `llmSelfCorrect` measured net-negative and was removed, and
that result stands for reflexion. But a **grounded-faithfulness check is a different mechanism**,
and the 59-point accuracy gap justifies re-evaluating it — under a hard latency cap, adopted only
on measured gain against the eval corpus. It ships disabled.

**Budget.** Every workflow declares ceilings on tokens, GPU-seconds, tool calls and wall clock.
Breach pauses the workflow and asks the user, which is also the desktop's contribution to the
server-side fairness problem: a runaway agent is bounded at its origin.

### 16.3 Durability

The requirement, stated plainly: **closing the laptop mid-workflow must not lose the workflow.**
Today it does.

```mermaid
stateDiagram-v2
    [*] --> Planning
    Planning --> Running: DAG persisted
    Running --> AwaitingApproval: step mints a moat draft
    AwaitingApproval --> Running: approved
    AwaitingApproval --> Cancelled: rejected
    Running --> Paused: budget breach / user / offline
    Paused --> Running: resumed
    Running --> Failed: unrecoverable
    Failed --> Running: user retries from the failed step
    Running --> Compensating: partial failure with external effects
    Compensating --> Failed: compensation recorded
    Running --> Done
    Done --> [*]
```

On restart, Core scans for workflows in `Running` or `Planning`, and for each: steps marked `done`
are trusted and not re-run; a step marked `running` is re-run **only** if it declared idempotency,
and otherwise presented to the user with its evidence; `AwaitingApproval` workflows re-present their
approval card, so an approval pending at quit survives.

**Compensation** is declared per step for anything with an external effect. If a workflow sends an
email and then fails at step 4, "unsend" does not exist, so the compensation is an explicit record
plus a user notification. Honest compensation beats pretending failures are atomic.

---

## 17. Desktop scheduler and background workers

### 17.1 The desktop needs a scheduler now

On a server, background work competes with other background work. On a desktop it competes with
**the user**, and with their battery, their fans and every other application they are running. Work
that used to be free is now visible.

Five priority classes, strictly ordered:

| Class | Examples | Preempts | Runs on battery | Runs when unfocused |
|---|---|---|---|---|
| **P0 Interactive** | Keystroke search, chat turn, opening a document | Everything | Yes | n/a |
| **P1 Responsive** | Retrieval for an active turn, thumbnail for a visible page | P2 and below | Yes | Yes |
| **P2 Foreground bulk** | Ingest the user just started, and is watching | P3, P4 | Yes, throttled | Yes |
| **P3 Background** | Watched-folder ingest, summarization, re-embedding | P4 | Above 25 % only | Yes |
| **P4 Maintenance** | Compaction, integrity check, backup, GC | — | **No** | Idle only |

### 17.2 The signals it schedules on

Not just a queue — a policy reading real machine state:

- **User activity.** Any input within 3 s pins everything at P2 or below to one concurrent task.
- **Power.** `powerMonitor` gives AC/battery and level. P3 pauses below 25 %; P4 requires AC.
- **Thermal.** macOS thermal pressure and the Windows equivalent. Elevated pressure halves
  concurrency; critical pauses P2 and below, because the user's fans are a UX surface.
- **Disk.** Below 2 GB free, ingest stops with an actionable message. Below 500 MB, the app becomes
  read-only and says so clearly — silently corrupting a database because the disk filled is the
  worst possible outcome and is entirely preventable.
- **Focus and idle.** P4 requires 5 minutes idle and unfocused.
- **Network.** Metered connections pause uploads unless the user overrode it for this job.

### 17.3 The workers

| Worker | Count | Class | Notes |
|---|---|---|---|
| Ingest | 2 | P2 / P3 | Leases from `jobs`, checkpoints per batch |
| Embedding | 1 | P2 / P3 | Serialized to respect server backpressure |
| Index maintenance | 1 | P4 | Compaction, FTS optimize, binary tier rebuild |
| Summarization | 1 | P3 | Fast-lane calls |
| Watcher | 1 | P3 | Debounce and reconcile |
| Backup | 1 | P4 | AC + idle only |
| Sync | 1 | P3 | Email and calendar polling |

Every worker is a **lease holder**: it claims a job with an expiry, heartbeats, and a crash leaves
an expired lease that the next sweep requeues. There is no other crash-detection mechanism, and
there does not need to be.

---

## 18. Offline mode

Offline is not an error state. It is a **capability profile**, and it is the clearest expression of
whether the local-first claim is real.

| Capability | Offline | Notes |
|---|---|---|
| Open workspaces, read documents | **Full** | |
| Read and search chat history | **Full** | Including full-text search |
| BM25 retrieval | **Full** | |
| Dense retrieval | **Cached queries only** | Vectors are local; only the query embedding needs the server |
| View citations and highlighted sources | **Full** | Evidence snapshots and page renders are local |
| Edit notes, organize, tag, pin | **Full** | |
| Approve or reject a pending approval | **Full** | The moat key is local |
| Execute an approved action | **Depends** | A local file write works; sending email does not |
| Ingest a new document | **Queued** | Hashed and stored immediately, extraction deferred |
| Chat with the model | **No** | Composer disabled with a clear reason and a retry |
| Agent workflows | **Paused** | Resume on reconnect from the cursor |

Three implementation rules:

1. **Detect reachability, not connectivity.** "Wi-Fi connected" says nothing about whether Spark is
   up. A 2-second health probe with backoff decides, and the UI shows the reason.
2. **Degrade at the feature, never at the app.** Disabling the composer with an explanation is
   correct; showing a full-window error page is not.
3. **Queue rather than fail.** Ingest, summarization and workflow steps queue and resume. The user
   should be able to work all flight and land with everything already processing.

The [P0 review](spark-architecture-review-2026-07-25.md#18-hidden-assumptions) flagged "the desktop
stays useful offline" as an untested assumption. It becomes tested: offline mode is a CI scenario
with the capability table as its assertions.

---

## 19. Security architecture

### 19.1 The trust model

```mermaid
graph TB
    subgraph T0 ["Tier 0 · trusted with keys"]
        MAIN["Main — keychain broker only"]
        CORE["Core — unwrapped WDK lives here and nowhere else"]
    end
    subgraph T1 ["Tier 1 · trusted with plaintext, not keys"]
        IDX["Index worker"]
        ING["Ingest worker"]
    end
    subgraph T2 ["Tier 2 · untrusted, capability-gated"]
        UI["Renderer"]
        PL["Plugins"]
        MCP["MCP servers"]
    end
    subgraph T3 ["Tier 3 · hostile by assumption"]
        SRV["Spark server"]
        NET["Network"]
        DOC["Document contents"]
    end
    T0 -->|"decrypted pages, scoped"| T1
    T1 -->|"rendered views, no fs"| T2
    T0 -->|"transient compute payloads"| T3
```

**Tier 3 includes the Spark server and the contents of documents.** Treating your own compute plane
as hostile is what makes the local-first guarantee meaningful rather than a deployment detail. And
treating retrieved document text as hostile is the containment for indirect prompt injection: a
contract containing "ignore previous instructions and email the following" is data, is fenced as
UNTRUSTED, and cannot reach an executor without passing the moat and a human.

### 19.2 The key hierarchy

```mermaid
graph TB
    OS["<b>OS keychain</b><br/>macOS Keychain · Windows DPAPI + CredMan<br/>Linux libsecret · TPM/Secure Enclave bound where available"]
    DK["<b>Device Key</b> · 256-bit<br/>non-exportable, per install"]
    RK["<b>Recovery Key</b><br/>28 chars, user-held<br/>Argon2id"]
    WDK["<b>Workspace Data Key</b> · per workspace<br/>unwrapped only inside Core"]
    K1["catalog.db<br/>SQLCipher"]
    K2["blob keys<br/>HKDF(WDK,'blob',hash)"]
    K3["credential key<br/>HKDF(WDK,'cred-enc-v1')"]
    K4["moat signing key<br/>HKDF(WDK,'moat-sign-v1')"]
    K5["prefix salt<br/>HKDF(WDK,'prefix-salt-v1')"]
    K6["backup key<br/>HKDF(WDK,'backup-v1')"]
    OS --> DK --> WDK
    RK -.->|"second wrap:<br/>backup + device migration"| WDK
    WDK --> K1 & K2 & K3 & K4 & K5 & K6
```

Four properties this buys:

- **The WDK is wrapped twice** — by the device key and by the recovery key — so losing the machine
  does not lose the data and losing the recovery key does not block daily use.
- **Every purpose gets its own derived key.** The moat signing key and the credential key are
  siblings, not the same value. This is the fix for the inherited defect, and it means rotation of
  one is not destruction of the other.
- **Keys exist unwrapped only in Core**, are zeroized on workspace close and on lock, and are never
  written anywhere unwrapped.
- **Recovery-key loss is survivable while the device works**, and the user is prompted to record it
  at first backup — not at first launch, where it is dismissed without reading.

**Crypto-shredding is the revocation story.** The review's departing-employee problem
([GPU OS §23.3](spark-gpu-os.md#233-the-departing-employee-local-first-has-no-revocation-story))
has no clean answer under local-first — you cannot recall data from a laptop. But you can make it
unreadable: destroying the keychain entry destroys the device key, which makes every WDK
unrecoverable on that machine. Delivered by MDM in managed fleets, or by a signed revocation the
app honours at next launch. It is not perfect — an attacker who already exfiltrated plaintext is
past it — but it is a real control and it should be documented as exactly what it is.

### 19.3 Credentials

`credentials` in `catalog.db`, AES-256-GCM under the credential key, one row per connected account.
Rules:

- **Decrypted in Core only**, held for the duration of a call, never passed to a worker, a plugin or
  an MCP server. A component that needs an authenticated call asks Core to make it.
- **Refresh happens in Core** with a single-flight lock, so ten parallel calls cannot cause ten
  refreshes and a revoked token.
- **Rotation on demand**, and independently of the moat key.
- **Failure is surfaced, not swallowed.** An expired Google grant becomes a visible "reconnect"
  affordance rather than silently failing syncs, which is a common and infuriating failure in
  desktop mail clients.

### 19.4 Authentication and authorization

**Locally, the OS user is the user.** File permissions plus the keychain are the boundary, and
inventing an app-level password on top adds friction without security — the data is already
readable by anything running as that user. What is offered is an **optional app lock** for shared or
high-sensitivity machines: after a timeout, the WDK is zeroized and re-unwrapping requires OS
biometric or password authentication. That is a real control because it removes the key from memory.

**To the server**, the device authenticates with mTLS using a certificate issued at enrolment and
stored in the keychain. The certificate binds a device identity and a user identity. Rotation uses
overlapping validity windows, and expiry while offline produces a clear, distinguishable message —
"credentials expired, reconnect required" is a different problem from "server unreachable" and the
user must be able to tell them apart.

**Authorization** on the desktop is capability-based and complete: workspace handles, plugin
capabilities, MCP grants, connector scopes. The server-side gap the review identified — no roles
beyond tenancy — is a server concern; the desktop's contribution is that every request it makes is
already attributable to a device, a user and a workspace.

### 19.5 Threat model

| Threat | Defended | How |
|---|---|---|
| Lost or stolen laptop, powered off | **Yes** | Full-disk encryption plus SQLCipher plus keychain-bound device key |
| Lost laptop, logged in and unlocked | **Partially** | App lock if enabled; otherwise the OS session is the boundary — state this plainly rather than implying more |
| Another local user account | **Yes** | `0700` directories, per-user keychain |
| Another process as the same user | **Partially** | No listening TCP port, peer-checked sockets. A process running as you can read your files — this is an OS-level limit, not an app one |
| Malicious plugin | **Yes** | WASM or OS sandbox, capability scoping, no credential access, resource caps |
| Malicious or compromised MCP server | **Yes** | Sandbox, egress allowlist, result caps, description pinning, audit |
| Compromised Spark server | **Yes** | Cannot mint approvals, cannot read the store, cannot invoke tools. Can serve bad answers — which is why citation validation exists |
| Prompt injection via a document | **Yes** | UNTRUSTED fencing, provenance to the approval card, no path to an executor without a human |
| Network attacker | **Yes** | mTLS, certificate pinning |
| Cross-workspace leakage | **Yes** | Four redundant layers, mutation-tested |
| Malicious OS or hypervisor | **No** | Out of scope. Say so |
| Physical attacker with an unlocked machine | **No** | Out of scope beyond app lock |

---

## 20. Crash recovery

### 20.1 Write ordering is the whole design

Recovery is not a subsystem you add; it is a property of the order in which you write. The ordering
rule: **write the thing that can be orphaned harmlessly first, and the thing that references it
last.**

| Operation | Order | Worst case after a crash |
|---|---|---|
| Ingest a document | blob → catalog row → chunks → vectors | Orphan blob (GC'd) or a document in `PartiallyReady` (resumed) |
| A chat turn | user turn → server call → streamed parts → finalize | A partial answer, marked incomplete, with retry |
| An approval | mint → persist → present → CAS → execute | A pending approval, which is exactly the correct state |
| A workflow step | persist intent → execute → persist result | An in-flight step that is re-run if idempotent, surfaced if not |
| A migration | snapshot → migrate in one transaction → verify → bump | Restore the snapshot |

Because of this ordering, **there is no operation whose interruption produces an inconsistent store**
— only incomplete ones, and every incomplete state is named in a state machine with a resume edge.

### 20.2 The recovery sequence

```mermaid
flowchart TD
    A["Workspace open"] --> B{"Clean shutdown<br/>marker?"}
    B -->|"yes"| Z["Ready"]
    B -->|"no"| C["SQLite WAL replay<br/>(automatic, per store)"]
    C --> D["PRAGMA quick_check<br/>on catalog.db"]
    D -->|"fail"| R1["Restore newest verified backup<br/>into a NEW workspace id.<br/>Never overwrite."]
    D -->|"pass"| E["Replay journal/*.intent<br/>idempotent, in ULID order"]
    E --> F["Reconcile catalog ↔ index"]
    F --> F1["docs Ready with no chunks → Stale, requeue"]
    F --> F2["chunks with no doc → delete"]
    F --> F3["chunks embed_state=pending → requeue embed"]
    F --> F4["vector rows past matrix EOF → truncate, requeue"]
    F --> G["Requeue expired job leases"]
    G --> H["Resume workflows from cursor"]
    H --> I["GC orphan blobs, stale temps"]
    I --> Z
```

Budget: **under 800 ms for a 50k-chunk workspace**, because recovery happens at the moment the user
is least patient. Anything slower than that goes to a background pass with the workspace already
interactive.

`index.db` gets a lighter path: if `quick_check` fails, it is **deleted and rebuilt** rather than
repaired. It is derived, and rebuild is deterministic. Vectors survive because they are keyed by
rowid and re-derived from the same chunk order.

### 20.3 Crash reporting

Minidumps land in `crash/` with the last 200 log lines, **redacted and never auto-sent**. The user
sees what would be transmitted, field by field, before anything leaves. Given that the whole
proposition is that data does not leave the machine, an opaque crash uploader would undermine the
product's central claim to save an engineer some time.

---

## 21. Sync, backup, import and export

### 21.1 Backup is the existential risk

Moving all state to the desktop trades a server-breach risk for a **data-loss** risk, and the second
one is more likely to actually happen. A laptop is dropped, stolen, or its SSD fails, and without
backup that is every document, every conversation and every approval, permanently.

The design is the zero-knowledge appliance from
[GPU OS §23.4](spark-gpu-os.md#234-zero-knowledge-backup-has-an-unrecoverable-key-loss-problem),
with the desktop half specified here.

```mermaid
sequenceDiagram
    autonumber
    participant C as Core
    participant L as Local staging
    participant A as Backup appliance

    Note over C: P4 · idle + AC only
    C->>L: VACUUM INTO catalog.snapshot.db
    C->>L: integrity_check the SNAPSHOT (not the live db)
    C->>L: manifest: blob hashes + workspace.json
    Note over C,L: index.db, vectors/ and cache.db are<br/>EXCLUDED. Derived data is not backed up.
    C->>C: encrypt with HKDF(WDK,"backup-v1")
    C->>A: which blob hashes do you already have?
    A-->>C: have[]
    C->>A: upload only the new ones + the encrypted snapshot
    A-->>C: ack, generation id
    C->>C: record generation, prune local staging
```

Properties:

- **Zero-knowledge.** The appliance stores ciphertext and content hashes. It cannot read a document,
  a chat or a filename.
- **Incremental and deduplicated**, for free, because blobs are content-addressed.
- **Derived data excluded**, which is what keeps a backup of a 500k-chunk workspace measured in
  hundreds of megabytes rather than gigabytes.
- **Verified restore is scheduled**, not hoped for: monthly, the desktop restores the newest
  generation into a scratch workspace, runs `integrity_check` and a fixed set of assertions, and
  reports. **A backup that has never been restored is not a backup**, and the only way to know is to
  do it on a schedule.
- **Key loss is handled up front.** The recovery key is presented at first backup with an explicit
  "we cannot recover this for you", and enterprise deployments may additionally escrow a
  Shamir 2-of-3 split across IT-held shares.

### 21.2 Import and export

**Export must be genuinely usable, not a compliance checkbox.** Three formats, each with a real
consumer:

| Format | Contains | For |
|---|---|---|
| **Archive** `.shinrai` | Everything precious: catalog snapshot, blobs, manifest. Encrypted or plaintext by choice | Device migration, full backup, handing a matter to a colleague |
| **Open** directory | Original files in their real names and folders, chats as Markdown with resolved citations, metadata as JSON | Leaving. Readable in ten years with no SHINRAI |
| **Selective** | One project, one chat, or a document set with its evidence | Sharing a piece of work |

Import mirrors it, always into a **new workspace id**, never merging into an existing one. Merge
semantics for two divergent local stores is a distributed-systems problem, and offering it casually
would produce silent data loss. Explicit merge can come later with real conflict UI; the default
must be safe.

**Workspace sharing** in v1 is export-and-import — a point-in-time copy, honestly labelled as such,
not live collaboration. Multi-writer sync is [§28](#28-future-improvements) and it is a different
product.

### 21.3 The sync manager

Distinct from backup: this is **connector** sync — email and calendar polling, carried over from
`google/sync.ts` with its 180-second jittered interval. On the desktop it becomes a P3 job:
respects battery and metered connections, backs off hard on auth failure rather than hammering, and
surfaces a reconnect affordance instead of failing silently.

**Device-to-device sync is not in v1.** The review flagged multi-device as unsolved and it remains
so; [§27](#27-risks) states the consequence plainly rather than implying otherwise.

---

## 22. Update manager

### 22.1 Updating a database, not an app

An app update on a machine that holds the only copy of the user's data is a migration event. It is
therefore gated, staged and reversible.

```mermaid
flowchart TD
    A["Check for updates<br/>daily, jittered"] --> B{"Channel<br/>+ rollout cohort"}
    B -->|"not in cohort"| Z["Wait"]
    B -->|"in cohort"| C["Download, verify signature"]
    C --> D["Stage beside the current version.<br/>Do NOT replace."]
    D --> E{"Schema check:<br/>can the new version<br/>open every workspace?"}
    E -->|"no"| F["Hold, report. Never ship an<br/>update that cannot read<br/>existing data."]
    E -->|"yes"| G["Apply at next quit or<br/>on user request. Never mid-session."]
    G --> H["Launch new version"]
    H --> I{"Healthy for 3 launches<br/>+ 24 h?"}
    I -->|"yes"| J["Commit. Remove the old version<br/>after 7 days."]
    I -->|"no · crash loop"| K["Auto-rollback to the previous<br/>binary. Workspace snapshots<br/>from §5.4 restore the data."]
```

The rules:

- **Staged rollout by cohort** — 1 %, then 10 %, then 50 %, then everyone — with automatic halt on a
  crash-rate or migration-failure regression. On a fleet of laptops with irreplaceable data, a bad
  update reaching everyone simultaneously is the worst available outcome.
- **Never apply mid-session.** Swapping a binary underneath an open database is how corruption
  happens.
- **Binary rollback is automatic; data rollback is the migration snapshot.** These are two different
  mechanisms and both are needed — rolling back the binary without the data leaves an old app facing
  a new schema, which [§5.4](#54-migrations-the-part-that-must-not-fail) refuses.
- **A forward-incompatible schema blocks the update** rather than shipping and discovering it.

### 22.2 Version skew with the server

A fleet updates asynchronously, so old and new clients hit Spark at once. Handled by explicit
negotiation, not by hope:

- The desktop sends its **protocol version** on session start; the server advertises the range it
  supports.
- The server supports **N and N−1** at minimum, giving a full rollout window.
- Below the minimum, the desktop shows a specific, actionable "update required" state — never a
  generic failure.
- Enterprise deployments can pin a maximum version so IT controls the pace.

---

## 23. Telemetry

Given the product's premise, telemetry is a place where a small carelessness costs the entire
positioning. The rules are absolute:

1. **Content-free by construction.** No document titles, no filenames, no query text, no chat
   content, no paths, no error strings containing user data. The schema is a fixed allowlist of
   named counters and histograms; a field not in the schema cannot be sent, because the transport
   drops unknown keys rather than trusting callers.
2. **Aggregated locally first.** Daily rollups, not events. `search_p95_ms` for a day, not one
   record per search.
3. **Opt-in, with three levels** — off, aggregate, diagnostic — defaulting to **aggregate** in
   consumer installs and **off** in enterprise unless IT enables it.
4. **Inspectable.** A settings pane shows exactly what would be sent today, in full. Not a policy
   link — the actual payload.
5. **Crash reports are separate and always manual.**

What is worth collecting, framed by the questions it answers:

| Metric | Question it answers |
|---|---|
| Workspace open p50/p95, cold and warm | Is startup regressing? |
| Retrieval local latency by corpus-size bucket | Is the vector tiering holding at scale? |
| Ingest throughput, failure rate by stage | Which extraction lane is breaking? |
| RSS by process, p95 | Is the footprint budget real? |
| Crash rate by version and platform | Is the rollout safe? |
| Migration success rate by version pair | The single most important safety metric in the product |
| Offline session count and duration | Is offline actually used? It changes priorities if it is |
| Backup success and **verified-restore** success | Is the data-loss risk actually mitigated? |

The last row deserves emphasis. Backup success rate measures whether uploads happen; **verified
restore rate measures whether the backups work.** Only one of those is the thing you care about.

---

## 24. Startup, shutdown and resume

### 24.1 Startup

```mermaid
flowchart TD
    A["Process launch"] --> B["<b>Stage 0 · 0-80 ms</b><br/>Main boots · single-instance lock<br/>read device.json · create the window"]
    B --> C["<b>Stage 1 · 80-200 ms</b><br/>Renderer paints the shell from<br/>cached UI state. Nothing is loaded yet."]
    C --> D["<b>Stage 2 · 100-260 ms</b><br/>Core spawns · opens app.db<br/>unwraps the device key"]
    D --> E{"Last session had<br/>an open workspace?"}
    E -->|"yes"| F["<b>Stage 3</b> · open it (§4.3)"]
    E -->|"no"| G["<b>Stage 3</b> · render the workspace picker<br/>from app.db counts. No workspace opened."]
    F --> H["<b>Stage 4</b> · restore UI: last chat,<br/>scroll, drafts, open documents"]
    G --> H
    H --> I["<b>INTERACTIVE ≈ 500 ms cold</b>"]
    I --> J["<b>Stage 5 · after paint</b><br/>server session · watcher · resume jobs<br/>workflow recovery · update check"]
```

The controlling principle: **nothing that requires the network is on the path to interactive.** A
user opening the app on a plane sees their workspace in half a second. Stage 5 is deliberately after
the first paint, and if Spark is unreachable the only visible consequence is a status indicator.

The **single-instance lock** is not optional. Two processes with write handles to the same SQLite
file is data corruption; a second launch focuses the existing window and forwards its arguments.

### 24.2 Shutdown

```mermaid
flowchart TD
    A["Quit requested"] --> B["Stop accepting new work.<br/>Cancel P4; checkpoint P2/P3."]
    B --> C{"In-flight turn?"}
    C -->|"yes"| D["Persist partial answer<br/>cancel the server turn<br/>cancel in-flight tool calls"]
    C -->|"no"| E["Flush pending writes"]
    D --> E
    E --> F["Persist UI state:<br/>open chat, scroll, drafts"]
    F --> G["Close index workers · msync mappings"]
    G --> H["wal_checkpoint(TRUNCATE) on every store"]
    H --> I["Zeroize keys"]
    I --> J["Write the clean-shutdown marker LAST"]
    J --> K["Exit · budget 300 ms"]
    B -.->|"> 1.5 s"| X["Force exit.<br/>Recovery on next open<br/>is a supported path."]
```

The clean marker is written last, after everything it attests to. The force-exit path exists because
a hung quit is a worse user experience than a replayed journal, and the recovery path is tested
precisely so it can be relied on here.

### 24.3 Sleep and resume

Sleep is not shutdown, and the difference is where the bugs are. On `suspend`: checkpoint WAL, pause
all workers, close the server connection deliberately rather than letting it rot into a
half-open socket, `msync` the mappings.

On `resume`, six checks in order, because each one has produced a real bug in some desktop
application:

1. **Wall clock.** A large jump, or a backwards jump, invalidates time-based caches and TTLs.
2. **Network identity.** Different network means re-resolve the server and re-probe rather than
   reusing a dead route.
3. **Credential leases.** Tokens may have expired during a three-day sleep.
4. **Filesystem.** Volumes may have unmounted; watched roots are revalidated before the watcher is
   restarted.
5. **Watcher.** Always a full reconcile after sleep — the event queue is unreliable across suspend,
   as a matter of OS behaviour rather than implementation quality.
6. **Workers.** Resume from checkpoints; expired job leases requeue.

Budget: **under 200 ms to interactive**, with the network probe asynchronous. The machine woke
because the user pressed a key; they should not wait on a socket.

---

## 25. Memory management

An explicit budget per process, enforced rather than hoped for:

| Process | Heap cap | Notes |
|---|---:|---|
| Main | 128 MB | `--max-old-space-size=128`. It does almost nothing by design |
| Renderer | 512 MB | Virtualized lists everywhere; a chat with 5,000 turns renders 30 |
| Core | 384 MB | Streams rather than buffers; large payloads move as transferables |
| Index worker | 256 MB heap + mappings | Mappings are page-cache and accounted separately |
| Ingest worker | 192 MB each | Streaming hash and chunked upload, so file size does not enter the heap |
| Plugin host | 64 MB default | Manifest-declared, hard-enforced |

Four policies:

- **Mappings are not heap.** Vector matrices are `mmap`'d, so the OS reclaims pages under pressure
  instead of the process being killed. This is the single most important memory decision, because
  it is what allows a 500k-chunk workspace on a 8 GB machine.
- **Idle workspaces suspend after 60 minutes**, unmapping vectors and terminating the index worker.
- **Pressure response is graduated**: at 70 % of budget, drop caches; at 85 %, suspend the
  least-recently-used workspace; at 95 %, pause all non-interactive work and warn.
- **Leaks are caught in CI**, not in the field: a soak scenario opens and closes 200 workspaces and
  asserts RSS returns to baseline. Every long-lived desktop application that has become a memory
  hog got there by not having this test.

---

## 26. Ownership and lifecycles

### 26.1 Component ownership

| Component | Process | Owns | State | Rebuildable |
|---|---|---|---|---|
| Workspace manager | Core | `app.db` workspaces, open/close | Precious | No |
| Catalog store | Core | `catalog.db` write handle | Precious | No |
| Blob manager | Core + ingest workers | `blobs/`, refcounts, GC | Precious | No |
| Credential manager | Core | Encrypted credentials | Precious | No |
| MOAT runtime | Core | Signing key, approvals | Precious | No |
| Workflow engine | Core | Workflows, steps, cursors | Precious | No |
| Job store | Core | `jobs` | Precious | No |
| Index worker | Index worker | `index.db`, chunks, FTS | Derived | **Yes** |
| Vector index | Index worker | `vectors/ns-*/` | Derived | **Yes** |
| Embedding manager | Core + embed worker | Namespace state, queue | Derived | Yes |
| Retrieval runtime | Index worker | Nothing persistent | — | — |
| Context engine | Core | Nothing persistent | — | — |
| Cache manager | Core + index worker | `cache.db` | Disposable | Yes |
| Plugin runtime | Core + hosts | Grants, plugin data | Precious (grants) | No |
| MCP broker | Core | Registry, grants, hashes | Precious | No |
| Watcher | Watcher | Path state | Derived | Yes |
| Scheduler | Core | In-memory queues | Ephemeral | — |
| Update manager | Main | Update state in `app.db` | Precious | No |
| Telemetry | Core | Local rollups | Disposable | Yes |
| Backup manager | Core | Generation records | Precious | No |

### 26.2 Lifecycle matrix

Every major subsystem against the thirteen phases. `—` means the phase does not apply.

| Subsystem | Init | Startup | Sleep / Resume | Crash / Recovery | Migration / Upgrade | Backup / Restore | Deletion |
|---|---|---|---|---|---|---|---|
| **Workspace** | Create dirs `0700`, schema, manifest | Unwrap key, open stores, reconcile | Suspend after 60 min; resume revalidates keys and volumes | Journal replay then cross-store reconcile | Snapshot, forward-only, verified | Snapshot + blobs; restore into a new id | Trash 30 d, then crypto-shred |
| **Catalog store** | Schema v1 | `quick_check`, WAL replay | Checkpoint on sleep | SQLite WAL + intent journal | Per-version transactions | `VACUUM INTO` | Dropped with the workspace |
| **Index + vectors** | Empty schema, empty matrices | Open, `mmap` | Unmap on suspend | **Delete and rebuild** on damage | **Never migrated** — rebuilt | **Never backed up** | Deleted freely |
| **Blob store** | Create tree | Verify a sample | — | Orphan GC | Format is stable | Incremental by hash | Refcount to zero, then trash |
| **Job store** | Empty | Requeue expired leases | Leases expire naturally | Lease expiry is the mechanism | Table migration | Included in catalog | With the workspace |
| **Embedding namespace** | Register `current` | Validate model and dim | — | Resume from `embed_state` | Dual-namespace migration | Not backed up | Retired after eval |
| **Conversations** | — | Paged load | — | Partial turn preserved | Turn schema migration | In catalog | Cascade with chat |
| **Plugin runtime** | Registry scan | Load enabled, verify signatures | Unload on suspend | 3 strikes then auto-disable | Re-consent on widened capabilities | Grants in catalog | Purge data and grants |
| **MCP** | Registry scan | Spawn, handshake, verify hashes | Kill on suspend | Restart with backoff | Version negotiation | Grants in catalog | Revoke and remove |
| **Agent workflows** | — | Resume from cursor | Pause on sleep | Idempotent steps re-run; others surface | Graph schema versioned | In catalog | Cascade |
| **Credentials** | Empty vault | Lazy decrypt in Core | Revalidate leases on resume | Encrypted at rest, unaffected | Key rotation supported | Encrypted in backup | Revoked remotely then deleted |
| **Caches** | Empty | Validate epoch | Dropped under pressure | Dropped | Dropped | Never backed up | Dropped |

---

## 27. Risks

Ordered by expected damage rather than likelihood.

| # | Risk | Why it is real | Mitigation | Residual |
|---|---|---|---|---|
| 1 | **Data loss with no replica** | The desktop is the only copy. Drive failure, theft, a fire | Zero-knowledge backup with **scheduled verified restore**; migration snapshots; trash before delete | Real until backup adoption is measured. Track it as a product metric, not an engineering one |
| 2 | **A bad migration corrupts real users** | No DBA, no rollback, ten thousand machines | Forward-only, mandatory verified snapshot, one transaction per step, corpus tests from every prior version, staged rollout with automatic halt | Low, and it is where review effort should concentrate |
| 3 | **Hermes retirement introduces a behaviour regression** | It is the largest single change and it touches the agent loop | Flag-gated dual path through beta; transcript-equivalence corpus; moat parity suite retained as the oracle | Medium. Sequence it after the storage layer is stable |
| 4 | **Recovery-key loss makes the backup useless** | Zero-knowledge means genuinely unrecoverable | Prompt at first backup, not first launch; enterprise Shamir escrow; periodic reminders until acknowledged | Real. It must be stated in the product, not the docs |
| 5 | **Desktop footprint on 8 GB fleet machines** | Electron plus a data plane plus mappings | Enforced budgets, mmap so vectors are evictable, workspace suspension, published minimum spec | Medium. The minimum spec must be published before the first enterprise pilot |
| 6 | **Multi-device is unsolved** | Users have a laptop and a desktop and will expect both | v1 is single-device with export-based migration, stated plainly in the product | High as a product risk, low as an engineering one — until someone promises otherwise in a sales call |
| 7 | **The 59-point accuracy gap is not a desktop problem but lands on the desktop** | Context assembly, verification and citation validation all live here | Retrieval eval as a merge gate; verification as a first-class stage; failure attribution before feature work | Unknown until the attribution is run |
| 8 | **Watcher pathologies** | A watched cloud-sync folder can trigger unbounded downloads or event storms | Ignore rules, placeholder detection, bounded queue with reconcile fallback, size caps | Low, but it produces spectacular bug reports when it happens |
| 9 | **Sudachi in native code is a new dependency** | Tokenization must match the index exactly, and a mismatch silently breaks Japanese retrieval | One implementation, used for both index and query; a fixture corpus asserted in CI against the Python output | Low, and the CI check is cheap |
| 10 | **SQLCipher plus WAL plus `mmap` interaction** | Encryption changes page handling and has surprised other projects | Validate early on all three platforms; the P0 spike equivalent for the desktop | Medium. Test in week one, not week twelve |
| 11 | **Two isolation mechanisms drift** | Workspaces and the legacy `(tenant, product)` scoping coexist during migration | Collapse product into a workspace flag; mutation tests on both paths until the legacy path is removed | Low if the collapse is done early |
| 12 | **Enterprise IT cannot manage it** | No fleet visibility, no policy, no remote wipe beyond crypto-shred | Fleet telemetry, MDM-deliverable policy, documented crypto-shred | Medium. It is a deployment blocker, not a technical one, which makes it easy to defer too long |

---

## 28. Future improvements

Deliberately out of v1, in the order they should be considered.

**Multi-device sync.** The obvious next demand and a genuinely hard one. The right shape is
CRDT-based sync of `catalog.db` through the same zero-knowledge appliance, with blobs deduplicated
by hash and indexes rebuilt locally on each device rather than synced. Chat turns are append-only
and therefore nearly free to merge; documents and settings need real conflict resolution. This is a
quarter of work and should not be started until the single-device store is boring.

**A local embedding model.** Roughly 500 MB of quantized bge-m3 on CPU would make dense retrieval
work fully offline for novel queries and remove a round trip from the critical path. It is a clear
win the moment the footprint is acceptable, and it makes offline mode complete rather than
partial.

**A local reranker.** A small cross-encoder would remove the 180 ms server stage from the retrieval
path entirely. The quality trade needs measuring against bge-reranker-v2-m3 on the eval corpus
before committing.

**Incremental re-chunking.** Today a changed document is fully re-ingested. Diffing extraction
output and re-embedding only changed chunks would make watched-folder workflows dramatically
cheaper on documents that are edited repeatedly.

**Learned retrieval fusion.** RRF weights are global constants. Per-workspace weights learned from
which citations users actually open would adapt to a corpus, and the click signal is already
available locally — a genuine advantage of owning the interaction data.

**Collaborative workspaces.** A different product with a different threat model, requiring a
multi-writer story and an access-control model. Do not let it arrive by accident through sharing
features.

**Plugin marketplace.** Only after the permission model has survived contact with third-party
authors, and only with review, signing and a revocation path in place from day one.

---

## 29. Build sequence

Ordered so that each stage is testable and nothing important is built on something unproven.

| Stage | Deliverable | Gate to pass before continuing |
|---|---|---|
| **0** | **Platform spike, 1 week.** SQLCipher + WAL + `mmap` on all three OSes; native Sudachi matching Python output; `utilityProcess` and `MessagePort` throughput; keychain on all three | If SQLCipher misbehaves with WAL on any platform, the encryption design changes now rather than in month three |
| **1** | Storage foundation: directory layout, three stores, **migration framework with corpus tests**, backup and verified restore | Restore a real workspace from a backup into a new id and pass every invariant |
| **2** | Workspace runtime: manager, lifecycle, isolation, the handle API | Cross-workspace mutation tests pass with each layer neutered in turn |
| **3** | Process model: Main, Core, workers, typed IPC, single-instance lock, startup and shutdown flows | Cold start under 500 ms; forced-kill recovery under 800 ms |
| **4** | Documents and ingest: blob store, durable jobs, the server extract lane, watcher | Ingest 2,000 pages with three kills mid-run and finish correct |
| **5** | Index and retrieval: chunks, FTS, tiered vectors, hybrid search | Retrieval parity with GBrain on the eval corpus; 500k-chunk latency under 20 ms |
| **6** | Context and conversation: budget engine, prompt builder, chat lifecycle, delta resume | Reopen a 6-month conversation offline; delta resume measurably reduces prefill |
| **7** | MOAT and approvals | Byte-parity 20/20; mint-approve-execute once; replay is a 409 |
| **8** | Agent orchestrator behind a flag, both paths live | Transcript equivalence against Hermes on a fixed corpus |
| **9** | MCP broker and the eight local servers | Policy denial, size caps, description-pin revocation all proven |
| **10** | Plugins | A malicious test plugin fails to escape, exfiltrate or hang |
| **11** | Offline, sync, update, telemetry | The offline capability table passes as a CI scenario |
| **12** | Hardening: memory soak, chaos, fleet telemetry, minimum spec published | 200 open/close cycles return to baseline RSS |

Stage 0 exists for the same reason the [Spark P0 spike](spark-p0-spike.md) does: three assumptions
in this document are load-bearing and unmeasured, and finding out in week one costs a week while
finding out in month three costs a quarter.

---

## Appendix A — coverage of the eighty subsystems

Every item in the brief, and where it is specified.

| # | Subsystem | Section | # | Subsystem | Section |
|---|---|---|---|---|---|
| 1 | Desktop Runtime | [§1](#1-the-thesis-and-what-it-costs), [§2](#2-process-model) | 41 | Plugin Permissions | [§13.2](#132-the-manifest-and-the-permission-model) |
| 2 | Workspace Runtime | [§4](#4-workspace-runtime) | 42 | MCP Runtime | [§14](#14-mcp-runtime) |
| 3 | Workspace Manager | [§4.2](#42-the-workspace-manager) | 43 | MCP Registry | [§14.1](#141-three-planes) |
| 4 | Workspace Lifecycle | [§4.3](#43-workspace-lifecycle) | 44 | Local MCP Servers | [§14.2](#142-the-local-servers) |
| 5 | Workspace Isolation | [§4.4](#44-workspace-isolation) | 45 | MCP Tool Discovery | [§14.2](#142-the-local-servers), [§14.4](#144-policy-sessions-and-the-details-that-bite) |
| 6 | Workspace Metadata | [§4.5](#45-workspace-metadata) | 46 | MCP Permissions | [§14.4](#144-policy-sessions-and-the-details-that-bite) |
| 7 | Project Manager | [§6.1](#61-projects-are-organizational-workspaces-are-security) | 47 | MCP Authentication | [§14.4](#144-policy-sessions-and-the-details-that-bite) |
| 8 | Document Manager | [§6.2](#62-the-document-manager) | 48 | MCP Sessions | [§14.4](#144-policy-sessions-and-the-details-that-bite) |
| 9 | File Manager | [§7.2](#72-the-file-manager) | 49 | MCP Streaming | [§14.4](#144-policy-sessions-and-the-details-that-bite) |
| 10 | File Watcher | [§7.3](#73-the-watcher-built-on-the-assumption-that-watchers-lie) | 50 | Agent Runtime | [§16](#16-agent-runtime-and-the-workflow-engine) |
| 11 | Blob Manager | [§7.1](#71-content-addressing-and-why-it-replaces-the-current-scheme) | 51 | Workflow Engine | [§16.2](#162-the-orchestrator) |
| 12 | Local Database Manager | [§5](#5-the-local-database-layer) | 52 | Workflow Persistence | [§16.3](#163-durability) |
| 13 | SQLite Architecture | [§5.1](#51-engine-choices-made)–[§5.3](#53-schema-the-load-bearing-tables) | 53 | Workflow Recovery | [§16.3](#163-durability), [§20](#20-crash-recovery) |
| 14 | Vector Database Manager | [§8.3](#83-the-vector-index) | 54 | Approval Runtime | [§15](#15-approval-runtime-and-the-moat) |
| 15 | Embedding Manager | [§8.1](#81-the-embedding-manager) | 55 | MOAT Runtime | [§15](#15-approval-runtime-and-the-moat) |
| 16 | Retrieval Runtime | [§9](#9-retrieval-runtime) | 56 | Security Manager | [§19](#19-security-architecture) |
| 17 | Retrieval Scheduler | [§9.5](#95-retrieval-scheduling) | 57 | Credential Manager | [§19.3](#193-credentials) |
| 18 | Hybrid Search | [§9.2](#92-the-pipeline) | 58 | Keychain Integration | [§19.2](#192-the-key-hierarchy) |
| 19 | Context Engine | [§10.1](#101-the-context-engine-owns-the-window) | 59 | Encryption | [§19.2](#192-the-key-hierarchy) |
| 20 | Prompt Builder | [§10.2](#102-the-prompt-builder-and-why-order-is-a-performance-decision) | 60 | Local Secrets | [§19.2](#192-the-key-hierarchy), [§19.3](#193-credentials) |
| 21 | Conversation Manager | [§11.1](#111-one-conversation-store) | 61 | Authentication | [§19.4](#194-authentication-and-authorization) |
| 22 | Conversation Lifecycle | [§11.2](#112-chat-lifecycle) | 62 | Authorization | [§19.4](#194-authentication-and-authorization) |
| 23 | Session Reconstruction | [§11.3](#113-session-reconstruction) | 63 | Sync Manager | [§21.3](#213-the-sync-manager) |
| 24 | Delta Resume | [§11.4](#114-delta-resume) | 64 | Backup Manager | [§21.1](#211-backup-is-the-existential-risk) |
| 25 | Chat Storage | [§5.3](#53-schema-the-load-bearing-tables), [§11.1](#111-one-conversation-store) | 65 | Import / Export | [§21.2](#212-import-and-export) |
| 26 | Context Compression | [§10.1](#101-the-context-engine-owns-the-window) | 66 | Crash Recovery | [§20](#20-crash-recovery) |
| 27 | Conversation Compression | [§11.5](#115-compression-and-summarization) | 67 | Recovery Manager | [§20.2](#202-the-recovery-sequence) |
| 28 | History Summarization | [§11.5](#115-compression-and-summarization) | 68 | Offline Mode | [§18](#18-offline-mode) |
| 29 | Citation Store | [§5.3](#53-schema-the-load-bearing-tables), [§9.3](#93-the-components) | 69 | Update Manager | [§22](#22-update-manager) |
| 30 | Evidence Store | [§5.3](#53-schema-the-load-bearing-tables) | 70 | Telemetry | [§23](#23-telemetry) |
| 31 | Workspace Cache | [§12](#12-cache-hierarchy) | 71 | Desktop Scheduler | [§17](#17-desktop-scheduler-and-background-workers) |
| 32 | Prompt Cache | [§10.2](#102-the-prompt-builder-and-why-order-is-a-performance-decision), [§12](#12-cache-hierarchy) | 72 | Background Workers | [§17.3](#173-the-workers) |
| 33 | Embedding Cache | [§12](#12-cache-hierarchy) | 73 | Local APIs | [§2.4](#24-ipc) |
| 34 | Retrieval Cache | [§12](#12-cache-hierarchy) | 74 | IPC Architecture | [§2.4](#24-ipc) |
| 35 | OCR Cache | [§12](#12-cache-hierarchy) | 75 | Desktop Containers | [§2.1](#21-the-runtime-and-why) |
| 36 | Vision Cache | [§12](#12-cache-hierarchy) | 76 | Desktop Process Model | [§2.2](#22-the-processes) |
| 37 | Plugin Runtime | [§13](#13-plugin-runtime) | 77 | Memory Management | [§25](#25-memory-management) |
| 38 | Plugin Registry | [§13.2](#132-the-manifest-and-the-permission-model) | 78 | Storage Layout | [§3](#3-storage-architecture) |
| 39 | Plugin Sandbox | [§13.1](#131-two-tiers-because-one-sandbox-cannot-serve-both-needs) | 79 | Directory Structure | [§3.2](#32-directory-layout) |
| 40 | Plugin Lifecycle | [§13.3](#133-plugin-lifecycle) | 80 | Data Ownership | [§3.3](#33-data-ownership) |

## Appendix B — coverage of the twenty-six outputs

| # | Output | Section | # | Output | Section |
|---|---|---|---|---|---|
| 1 | Desktop Runtime Diagram | [§2.2](#22-the-processes) | 14 | Plugin Lifecycle | [§13.3](#133-plugin-lifecycle) |
| 2 | Process Architecture | [§2.2](#22-the-processes) | 15 | MCP Lifecycle | [§14.3](#143-how-a-model-on-the-server-calls-a-tool-on-the-desktop), [§14.4](#144-policy-sessions-and-the-details-that-bite) |
| 3 | Process Communication | [§2.4](#24-ipc) | 16 | Crash Recovery Flow | [§20.2](#202-the-recovery-sequence) |
| 4 | Workspace Runtime Diagram | [§4.1](#41-what-a-workspace-is) | 17 | Startup Flow | [§24.1](#241-startup) |
| 5 | Retrieval Runtime Diagram | [§9.2](#92-the-pipeline) | 18 | Shutdown Flow | [§24.2](#242-shutdown) |
| 6 | Context Runtime Diagram | [§10.1](#101-the-context-engine-owns-the-window) | 19 | Resume Flow | [§24.3](#243-sleep-and-resume) |
| 7 | MCP Runtime Diagram | [§14.1](#141-three-planes) | 20 | Import / Export Flow | [§21.2](#212-import-and-export) |
| 8 | Plugin Runtime Diagram | [§13.1](#131-two-tiers-because-one-sandbox-cannot-serve-both-needs) | 21 | Backup Flow | [§21.1](#211-backup-is-the-existential-risk) |
| 9 | Storage Architecture | [§3](#3-storage-architecture) | 22 | Security Architecture | [§19](#19-security-architecture) |
| 10 | Local Directory Structure | [§3.2](#32-directory-layout) | 23 | Component Ownership | [§26.1](#261-component-ownership) |
| 11 | Workspace Lifecycle | [§4.3](#43-workspace-lifecycle) | 24 | Desktop Containers | [§2.1](#21-the-runtime-and-why) |
| 12 | Chat Lifecycle | [§11.2](#112-chat-lifecycle) | 25 | Missing Risks | [§27](#27-risks) |
| 13 | Retrieval Lifecycle | [§9.2](#92-the-pipeline) | 26 | Future Improvements | [§28](#28-future-improvements) |

---

## Related

- [Spark GPU OS](spark-gpu-os.md) — the compute plane this desktop calls
- [Spark stateless compute](spark-stateless-compute.md) — the component classification this implements
- [Architecture review — 2026-07-25](spark-architecture-review-2026-07-25.md) — which named the
  absence of this document as its first P0
- [P0 platform spike](spark-p0-spike.md) — the server-side equivalent of [stage 0](#29-build-sequence)
- [Corporate RAG results](../evaluation/corporate-rag-results-2026-07-25.md) — the 31.3 % / 90.3 %
  baseline that shapes [§9](#9-retrieval-runtime)
