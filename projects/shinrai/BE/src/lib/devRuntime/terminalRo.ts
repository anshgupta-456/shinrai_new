/**
 * Phase 6 Wave 1 — read-only virtual terminal.
 * NO OS shell spawn. Whitelisted FS commands only.
 */
import { DevSandboxError } from "./sandbox.ts";
import { fsList, fsRead, fsStat } from "./fs.ts";
import { repoSearch } from "./search.ts";

export type TerminalRoResult = {
    command: string;
    argv: string[];
    stdout: string;
    stderr: string;
    exit_code: number;
};

const ALLOWED = new Set(["pwd", "ls", "cat", "stat", "find", "grep", "help"]);

function tokenize(line: string): string[] {
    const out: string[] = [];
    let cur = "";
    let quote: "'" | '"' | null = null;
    for (let i = 0; i < line.length; i++) {
        const ch = line[i]!;
        if (quote) {
            if (ch === quote) quote = null;
            else cur += ch;
            continue;
        }
        if (ch === "'" || ch === '"') {
            quote = ch;
            continue;
        }
        if (/\s/.test(ch)) {
            if (cur) {
                out.push(cur);
                cur = "";
            }
            continue;
        }
        // Reject shell metacharacters
        if ("|&;`$<>(){}".includes(ch) || ch === "\n") {
            throw new DevSandboxError(
                "shell_meta_forbidden",
                "shell metacharacters forbidden in read-only terminal",
                403,
            );
        }
        cur += ch;
    }
    if (quote) {
        throw new DevSandboxError("unclosed_quote", "unclosed quote", 400);
    }
    if (cur) out.push(cur);
    return out;
}

export function runReadonlyTerminal(
    rootPath: string,
    line: string,
    cwdRel = ".",
): TerminalRoResult {
    const raw = (line ?? "").trim();
    if (!raw) {
        throw new DevSandboxError("command_required", "command required", 400);
    }
    if (raw.length > 2_000) {
        throw new DevSandboxError("command_too_long", "command exceeds 2000 chars", 400);
    }
    // Hard reject obvious shell / mutation
    const lower = raw.toLowerCase();
    for (const bad of [
        "rm ",
        "rm\t",
        "git ",
        "sudo",
        "chmod",
        "chown",
        "curl",
        "wget",
        "ssh",
        "npm ",
        "node ",
        "python",
        "bash",
        "sh ",
        "cmd",
        "powershell",
        ">",
        "|",
        ";",
        "&&",
        "||",
        "$(",
        "`",
    ]) {
        if (lower.includes(bad.trim()) || raw.includes(bad)) {
            // carefully: check tokens after parse for most
        }
    }

    let argv: string[];
    try {
        argv = tokenize(raw);
    } catch (e) {
        if (e instanceof DevSandboxError) {
            return {
                command: raw,
                argv: [],
                stdout: "",
                stderr: e.message,
                exit_code: 1,
            };
        }
        throw e;
    }
    const cmd = argv[0] ?? "";
    if (!ALLOWED.has(cmd)) {
        return {
            command: raw,
            argv,
            stdout: "",
            stderr: `forbidden or unknown command: ${cmd}. Allowed: ${[...ALLOWED].join(", ")}`,
            exit_code: 127,
        };
    }

    // Reject git / mutation command names even if somehow listed
    if (cmd === "git" || cmd === "rm" || cmd === "mv" || cmd === "cp" || cmd === "touch") {
        return {
            command: raw,
            argv,
            stdout: "",
            stderr: "mutation / shell commands forbidden",
            exit_code: 126,
        };
    }

    try {
        switch (cmd) {
            case "help":
                return {
                    command: raw,
                    argv,
                    stdout:
                        "Read-only terminal. Commands: pwd, ls [path], cat <path>, stat <path>, find [prefix] <needle>, grep <needle> [prefix], help\n",
                    stderr: "",
                    exit_code: 0,
                };
            case "pwd":
                return {
                    command: raw,
                    argv,
                    stdout: (cwdRel || ".") + "\n",
                    stderr: "",
                    exit_code: 0,
                };
            case "ls": {
                const path = argv[1] ?? cwdRel ?? ".";
                const list = fsList(rootPath, path);
                const lines = list.entries.map((e) => {
                    const mark =
                        e.kind === "directory" ? "/" : e.kind === "symlink" ? "@" : "";
                    return `${e.name}${mark}`;
                });
                return {
                    command: raw,
                    argv,
                    stdout: lines.join("\n") + (lines.length ? "\n" : ""),
                    stderr: list.truncated ? "truncated\n" : "",
                    exit_code: 0,
                };
            }
            case "cat": {
                if (!argv[1]) {
                    return {
                        command: raw,
                        argv,
                        stdout: "",
                        stderr: "usage: cat <path>\n",
                        exit_code: 1,
                    };
                }
                const r = fsRead(rootPath, argv[1]);
                return {
                    command: raw,
                    argv,
                    stdout: r.content + (r.content.endsWith("\n") ? "" : "\n"),
                    stderr: r.truncated ? "truncated\n" : "",
                    exit_code: 0,
                };
            }
            case "stat": {
                if (!argv[1]) {
                    return {
                        command: raw,
                        argv,
                        stdout: "",
                        stderr: "usage: stat <path>\n",
                        exit_code: 1,
                    };
                }
                const s = fsStat(rootPath, argv[1]);
                return {
                    command: raw,
                    argv,
                    stdout: JSON.stringify(s, null, 2) + "\n",
                    stderr: "",
                    exit_code: 0,
                };
            }
            case "find":
            case "grep": {
                // find [prefix] needle  OR  grep needle [prefix]
                let needle: string;
                let prefix: string | undefined;
                if (cmd === "grep") {
                    needle = argv[1] ?? "";
                    prefix = argv[2];
                } else {
                    if (argv.length >= 3) {
                        prefix = argv[1];
                        needle = argv[2] ?? "";
                    } else {
                        needle = argv[1] ?? "";
                    }
                }
                if (!needle) {
                    return {
                        command: raw,
                        argv,
                        stdout: "",
                        stderr: `usage: ${cmd === "grep" ? "grep <needle> [prefix]" : "find [prefix] <needle>"}\n`,
                        exit_code: 1,
                    };
                }
                const sr = repoSearch(rootPath, needle, { pathPrefix: prefix, maxHits: 100 });
                const lines = sr.hits.map((h) => `${h.path}:${h.line}:${h.text}`);
                return {
                    command: raw,
                    argv,
                    stdout: lines.join("\n") + (lines.length ? "\n" : ""),
                    stderr: sr.truncated ? "truncated\n" : "",
                    exit_code: 0,
                };
            }
            default:
                return {
                    command: raw,
                    argv,
                    stdout: "",
                    stderr: `unknown command: ${cmd}\n`,
                    exit_code: 127,
                };
        }
    } catch (e) {
        const msg = e instanceof Error ? e.message : String(e);
        return {
            command: raw,
            argv,
            stdout: "",
            stderr: msg + "\n",
            exit_code: 1,
        };
    }
}
