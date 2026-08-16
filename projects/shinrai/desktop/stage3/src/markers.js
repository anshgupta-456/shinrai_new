/**
 * Clean-shutdown markers (§4.3 · §20 · §24.2).
 * Written LAST on close. Missing/false → Recovering on next open.
 */
import fs from "node:fs";
import path from "node:path";

export function markerPath(workspaceDir) {
  return path.join(workspaceDir, "shutdown.marker");
}

export function readMarker(workspaceDir) {
  const file = markerPath(workspaceDir);
  if (!fs.existsSync(file)) {
    return { clean: false, missing: true };
  }
  try {
    const j = JSON.parse(fs.readFileSync(file, "utf8"));
    return { clean: j.clean === true, at: j.at || null, missing: false };
  } catch {
    return { clean: false, missing: false, corrupt: true };
  }
}

/** Call at the START of open — clears clean bit so a crash mid-open is unclean. */
export function beginOpen(workspaceDir) {
  const file = markerPath(workspaceDir);
  fs.writeFileSync(
    file,
    JSON.stringify({ clean: false, phase: "opening", at: new Date().toISOString() }) + "\n",
    { encoding: "utf8" }
  );
}

/** Written LAST after flush / zeroize. */
export function writeCleanShutdown(workspaceDir) {
  const file = markerPath(workspaceDir);
  fs.writeFileSync(
    file,
    JSON.stringify({ clean: true, phase: "closed", at: new Date().toISOString() }) + "\n",
    { encoding: "utf8" }
  );
}

export function appendJournalIntent(workspaceDir, intent) {
  const dir = path.join(workspaceDir, "journal");
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  const id = intent.id || `${Date.now()}`;
  const file = path.join(dir, `${id}.intent`);
  fs.writeFileSync(file, JSON.stringify({ ...intent, id }, null, 2) + "\n", {
    encoding: "utf8",
  });
  return file;
}

export function listJournalIntents(workspaceDir) {
  const dir = path.join(workspaceDir, "journal");
  if (!fs.existsSync(dir)) return [];
  return fs
    .readdirSync(dir)
    .filter((f) => f.endsWith(".intent"))
    .sort()
    .map((f) => {
      const raw = fs.readFileSync(path.join(dir, f), "utf8");
      return { file: f, ...JSON.parse(raw) };
    });
}

export function clearJournalIntents(workspaceDir) {
  const dir = path.join(workspaceDir, "journal");
  if (!fs.existsSync(dir)) return 0;
  let n = 0;
  for (const f of fs.readdirSync(dir)) {
    if (f.endsWith(".intent")) {
      fs.unlinkSync(path.join(dir, f));
      n += 1;
    }
  }
  return n;
}
