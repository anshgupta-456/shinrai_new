/**
 * Sudachi mode-C wakati — same golden as Stage 0 Q2.
 * Uses stage0 venv sudachipy via persistent CLI (index+query must share one tokenizer).
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import readline from "node:readline";

const here = path.dirname(fileURLToPath(import.meta.url));
const stage0VenvPy = path.resolve(
  here,
  "../../stage0/.venv/Scripts/python.exe"
);
const stage0VenvPyUnix = path.resolve(here, "../../stage0/.venv/bin/python");
const cliPath = path.resolve(here, "../scripts/sudachi_cli.py");

function resolvePython(env = process.env) {
  if (env.SHINRAI_SUDACHI_PYTHON) return env.SHINRAI_SUDACHI_PYTHON;
  if (process.platform === "win32" && fs.existsSync(stage0VenvPy)) return stage0VenvPy;
  if (fs.existsSync(stage0VenvPyUnix)) return stage0VenvPyUnix;
  return "python";
}

export class SudachiTokenizer {
  constructor(env = process.env) {
    this.env = env;
    this._proc = null;
    this._rl = null;
    this._queue = [];
  }

  async start() {
    if (this._proc) return;
    const py = resolvePython(this.env);
    this._proc = spawn(py, [cliPath], {
      stdio: ["pipe", "pipe", "pipe"],
      env: this.env,
    });
    await new Promise((resolve, reject) => {
      const onErr = (err) => reject(err);
      this._proc.once("error", onErr);
      // Give interpreter a moment; CLI blocks on stdin
      setTimeout(() => {
        this._proc.removeListener("error", onErr);
        if (!this._proc || this._proc.exitCode != null) {
          reject(new Error("sudachi_cli failed to start"));
        } else resolve();
      }, 400);
    });
    this._rl = readline.createInterface({ input: this._proc.stdout });
    this._rl.on("line", (line) => {
      const waiter = this._queue.shift();
      if (!waiter) return;
      try {
        waiter.resolve(JSON.parse(line));
      } catch (err) {
        waiter.reject(err);
      }
    });
  }

  async tokenize(text) {
    await this.start();
    return new Promise((resolve, reject) => {
      this._queue.push({ resolve, reject });
      this._proc.stdin.write(JSON.stringify(text) + "\n");
    }).then((row) => row.tokens);
  }

  /** Wakati string for FTS5 — space-joined surfaces (GBrain convention). */
  async wakati(text) {
    const tokens = await this.tokenize(text);
    return tokens.join(" ");
  }

  async close() {
    if (this._rl) this._rl.close();
    if (this._proc) {
      try {
        this._proc.stdin.end();
      } catch {
        /* ignore */
      }
      this._proc.kill();
      this._proc = null;
    }
  }
}

/**
 * Compare tokenizer to Stage 0 golden fixture.
 * @returns {{ ok: boolean, n: number, mismatches: object[] }}
 */
export async function parityAgainstGolden(fixturePath, env = process.env) {
  const tok = new SudachiTokenizer(env);
  await tok.start();
  const mismatches = [];
  let n = 0;
  const lines = fs.readFileSync(fixturePath, "utf8").split(/\r?\n/).filter(Boolean);
  for (const line of lines) {
    const row = JSON.parse(line);
    n += 1;
    const got = await tok.tokenize(row.text);
    if (JSON.stringify(got) !== JSON.stringify(row.tokens)) {
      mismatches.push({ text: row.text, expected: row.tokens, got });
    }
  }
  await tok.close();
  return { ok: n > 0 && mismatches.length === 0, n, mismatches };
}
