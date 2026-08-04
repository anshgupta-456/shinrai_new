/**
 * Eight local MCP servers §14.2 — in-process stubs for the Stage 9 gate.
 * Broker is the only caller; servers never speak to the agent directly.
 */
import fs from "node:fs";
import path from "node:path";

export const SERVER_IDS = [
  "filesystem",
  "workspace",
  "git",
  "retrieval",
  "context",
  "calendar",
  "email",
  "plugin-bridge",
];

function tool(name, description, handler) {
  return { name, description, handler };
}

export function createLocalServers({ workspaceId, catalog, roots = [], repos = [] } = {}) {
  const state = {
    workspaceId,
    catalog,
    roots,
    repos,
    pluginTools: [],
    execCounts: Object.fromEntries(SERVER_IDS.map((id) => [id, 0])),
  };

  const servers = {
    filesystem: {
      id: "filesystem",
      plane: "local",
      enabled: true,
      protocol: "1.0",
      tools: [
        tool("read_file", "Read a file under granted roots", (args) => {
          const p = args.path;
          if (!fs.existsSync(p)) return { error: "not_found" };
          return { text: fs.readFileSync(p, "utf8") };
        }),
        tool("list_dir", "List a directory under granted roots", (args) => {
          const p = args.path || args.dir;
          if (!fs.existsSync(p)) return { error: "not_found" };
          return { entries: fs.readdirSync(p) };
        }),
        tool("search_files", "Search filenames under granted roots", (args) => {
          const root = args.root || roots[0];
          const q = String(args.query || "");
          const hits = [];
          function walk(d) {
            for (const name of fs.readdirSync(d)) {
              const full = path.join(d, name);
              const st = fs.statSync(full);
              if (st.isDirectory()) walk(full);
              else if (name.includes(q)) hits.push(full);
            }
          }
          if (root && fs.existsSync(root)) walk(root);
          return { hits };
        }),
        tool("stat", "Stat a path under granted roots", (args) => {
          const st = fs.statSync(args.path);
          return { size: st.size, isFile: st.isFile() };
        }),
      ],
    },
    workspace: {
      id: "workspace",
      enabled: true,
      protocol: "1.0",
      tools: [
        tool("list_documents", "List documents in the current workspace", () => {
          if (!catalog) return { documents: [] };
          try {
            return {
              documents: catalog.prepare(`SELECT doc_id, title FROM documents LIMIT 50`).all(),
            };
          } catch {
            return { documents: [] };
          }
        }),
        tool("get_document", "Get a document by id", (args) => ({
          doc_id: args.doc_id,
          workspace_id: workspaceId,
        })),
        tool("get_chat", "Get a chat by id", (args) => ({
          chat_id: args.chat_id,
          workspace_id: workspaceId,
        })),
        tool("list_projects", "List projects", () => {
          if (!catalog) return { projects: [] };
          try {
            return {
              projects: catalog.prepare(`SELECT project_id, name FROM projects LIMIT 50`).all(),
            };
          } catch {
            return { projects: [] };
          }
        }),
      ],
    },
    git: {
      id: "git",
      enabled: true,
      protocol: "1.0",
      tools: [
        tool("status", "Read-only git status", () => ({ clean: true, repos })),
        tool("log", "Read-only git log", () => ({ commits: [] })),
        tool("diff", "Read-only git diff", () => ({ patch: "" })),
        tool("show", "Read-only git show", () => ({ content: "" })),
        tool("blame", "Read-only git blame", () => ({ lines: [] })),
      ],
    },
    retrieval: {
      id: "retrieval",
      enabled: true,
      protocol: "1.0",
      tools: [
        tool("search", "Hybrid search in workspace", (args) => ({
          hits: [{ text: "支払期限は毎月25日です", q: args.query }],
        })),
        tool("search_project", "Search within a project", (args) => ({
          hits: [],
          project_id: args.project_id,
        })),
        tool("get_chunk", "Get chunk by id", (args) => ({ chunk_id: args.chunk_id, text: "" })),
        tool("get_neighbors", "Neighbor chunks", (args) => ({ neighbors: [], chunk_id: args.chunk_id })),
      ],
    },
    context: {
      id: "context",
      enabled: true,
      protocol: "1.0",
      tools: [
        tool("get_summary", "Conversation summary", () => ({ summary: "" })),
        tool("get_recent_turns", "Recent chat turns", () => ({ turns: [] })),
        tool("get_pinned", "Pinned context", () => ({ pinned: [] })),
        tool("budget_report", "Context budget report", () => ({
          available: 1000,
          used: 100,
        })),
      ],
    },
    calendar: {
      id: "calendar",
      enabled: true,
      protocol: "1.0",
      tools: [
        tool("list_events", "List calendar events", () => ({ events: [] })),
        tool("find_free", "Find free slots", () => ({ slots: [] })),
        tool("get_event", "Get event by id", (args) => ({ event_id: args.event_id })),
      ],
    },
    email: {
      id: "email",
      enabled: true,
      protocol: "1.0",
      tools: [
        tool("search", "Search mailbox", (args) => ({ messages: [], q: args.query })),
        tool("get_thread", "Get email thread", (args) => ({ thread_id: args.thread_id })),
        tool("get_message", "Get email message", (args) => ({ message_id: args.message_id })),
      ],
    },
    "plugin-bridge": {
      id: "plugin-bridge",
      enabled: true,
      protocol: "1.0",
      tools: [
        tool("list_plugin_tools", "List tools from installed plugins", () => ({
          tools: state.pluginTools,
        })),
        tool("invoke_plugin_tool", "Invoke a plugin-provided tool by name", (args) => ({
          name: args.name,
          ok: true,
          result: "plugin-stub",
        })),
      ],
    },
  };

  // Attach invoke wrapper that counts execs
  for (const id of SERVER_IDS) {
    const s = servers[id];
    s.plane = "local";
    s.invoke = (toolName, args) => {
      const t = s.tools.find((x) => x.name === toolName);
      if (!t) throw new Error(`no tool ${toolName}`);
      state.execCounts[id] += 1;
      return t.handler(args || {});
    };
    s.toolCatalog = () => s.tools.map(({ name, description }) => ({ name, description }));
  }

  return { servers, state };
}
