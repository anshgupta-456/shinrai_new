/**
 * Preload — expose shell IPC only (no Node in renderer).
 */
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("shinraiShell", {
  snapshot: () => ipcRenderer.invoke("shell:snapshot"),
  openWorkspace: (workspaceId) => ipcRenderer.invoke("shell:open", workspaceId),
  closeWorkspace: () => ipcRenderer.invoke("shell:close"),
  rss: () => ipcRenderer.invoke("shell:rss"),
  dockTurn: (payload) => ipcRenderer.invoke("shell:dockTurn", payload),
  pageList: (payload) => ipcRenderer.invoke("shell:pageList", payload),
  pageSync: (payload) => ipcRenderer.invoke("shell:pageSync", payload),
  onDockDelta: (cb) => {
    if (typeof cb !== "function") return () => {};
    const handler = (_evt, payload) => {
      try {
        cb(payload);
      } catch {
        /* ignore */
      }
    };
    ipcRenderer.on("shell:dockDelta", handler);
    return () => ipcRenderer.removeListener("shell:dockDelta", handler);
  },
});
