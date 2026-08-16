/**
 * connectors/github.ts — GitHub as a Connector (A2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * SECURITY
 * The PAT is stored AES-256-GCM encrypted (google/tokenStore.ts — the same
 * infrastructure that protects the Google refresh token) and decrypted ONLY
 * here, at call time. It is never returned by a route, never logged, and never
 * placed in a prompt: the LLM only ever sees normalized signals.
 *
 * LEAST PRIVILEGE
 * A PAT (not a broad OAuth app) so the operator grants exactly the scopes they
 * choose. We only ever READ. `SHINRAI_GITHUB_API_BASE` allows an on-prem GitHub
 * Enterprise host — no dependency on github.com.
 *
 * ON-PREM
 * This is the one permitted external call: retrieving the user's OWN authorized
 * data. No tenant data is sent (the query is scoped to the token's identity) and
 * inference stays local.
 */
import { decryptSecret } from "../google/tokenStore.ts";
import { openCredentialStore } from "../localFirst/index.ts";
import {
    disconnectedStatus,
    type Connector,
    type ConnectorContext,
    type ConnectorStatus,
    type NormalizedSignal,
} from "./types.ts";

const ID = "github" as const;
const NAME = "GitHub";
const CAPS = ["read_repos", "briefing"] as const;

const API_BASE = (process.env.SHINRAI_GITHUB_API_BASE || "https://api.github.com").replace(/\/$/, "");
const TIMEOUT_MS = Number(process.env.SHINRAI_GITHUB_TIMEOUT_MS) || 8000;

interface GhSearchItem {
    id: number;
    number: number;
    title: string;
    html_url: string;
    updated_at: string;
    repository_url?: string;
}

async function gh<T>(path: string, token: string): Promise<T> {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
    try {
        const res = await fetch(`${API_BASE}${path}`, {
            headers: {
                Authorization: `Bearer ${token}`,
                Accept: "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            signal: ctrl.signal,
        });
        if (!res.ok) {
            // Never echo the body — it can carry token hints on some 4xx.
            throw new Error(`github ${path} failed: ${res.status}`);
        }
        return (await res.json()) as T;
    } finally {
        clearTimeout(t);
    }
}

/** `https://api.github.com/repos/acme/web` → `acme/web` (display only). */
export function repoFromUrl(repositoryUrl?: string): string | undefined {
    if (!repositoryUrl) return undefined;
    const m = repositoryUrl.match(/repos\/([^/]+\/[^/]+)$/);
    return m ? m[1] : undefined;
}

export const githubConnector: Connector = {
    id: ID,
    name: NAME,
    capabilities: [...CAPS],

    async status(ctx: ConnectorContext): Promise<ConnectorStatus> {
        const account = openCredentialStore(ctx.tenant, ctx.product).getGithubAccount();
        if (!account) return disconnectedStatus(ID, NAME, [...CAPS]);
        return {
            id: ID,
            name: NAME,
            connected: true,
            // Login label only — the PAT stays encrypted.
            account: account.login,
            permissions: account.scopes.split(",").map((s) => s.trim()).filter(Boolean),
            capabilities: [...CAPS],
            sync: { state: "idle", last_sync: account.connected_at },
        };
    },

    async signals(ctx: ConnectorContext): Promise<NormalizedSignal[]> {
        const account = openCredentialStore(ctx.tenant, ctx.product).getGithubAccount();
        if (!account) return [];
        const token = decryptSecret(account.encrypted_token);
        const cap = Math.min(ctx.limit ?? 20, 20);

        // Two READ-only searches scoped to the token's own identity.
        const [reviews, issues] = await Promise.all([
            gh<{ items: GhSearchItem[] }>(
                `/search/issues?q=${encodeURIComponent("is:open is:pr review-requested:@me")}&per_page=${cap}`,
                token,
            ),
            gh<{ items: GhSearchItem[] }>(
                `/search/issues?q=${encodeURIComponent("is:open is:issue assignee:@me")}&per_page=${cap}`,
                token,
            ),
        ]);

        const out: NormalizedSignal[] = [];
        for (const it of reviews.items ?? []) {
            out.push({
                source: ID,
                kind: "pr_review_requested",
                id: String(it.id),
                title: it.title,
                detail: repoFromUrl(it.repository_url),
                at: it.updated_at,
                url: it.html_url,
            });
        }
        for (const it of issues.items ?? []) {
            out.push({
                source: ID,
                kind: "issue_assigned",
                id: String(it.id),
                title: it.title,
                detail: repoFromUrl(it.repository_url),
                at: it.updated_at,
                url: it.html_url,
            });
        }
        return out;
    },
};

/** Verify a PAT and resolve its login — used by the connect route before storing. */
export async function verifyGithubToken(token: string): Promise<{ login: string }> {
    const me = await gh<{ login?: string }>("/user", token);
    if (!me.login) throw new Error("github: token did not resolve a login");
    return { login: me.login };
}
