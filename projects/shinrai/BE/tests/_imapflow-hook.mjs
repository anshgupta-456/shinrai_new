// Module resolve hook: redirects the bare specifier "imapflow" to the in-memory stub next to this file.
// Registered with `module.register("./_imapflow-hook.mjs", import.meta.url)` by tests/email-ingest-imap.smoke.mjs
// BEFORE it imports the IMAP client, so the REAL syncImapInboxOnce (and the real mailparser) run against a
// mailbox the test controls. Nothing else is redirected.
export async function resolve(specifier, context, nextResolve) {
    if (specifier === "imapflow") {
        return { url: new URL("./_imapflow-stub.mjs", import.meta.url).href, shortCircuit: true };
    }
    return nextResolve(specifier, context);
}
