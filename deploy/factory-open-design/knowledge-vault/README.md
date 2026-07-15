# SHINRAI Knowledge Vault

This directory defines the Factory semantic projection using the Vault-LD
format. Markdown frontmatter is the human-editable face; `context.jsonld`
provides the shared vocabulary; Turtle and JSONL are derived artifacts.

The vault is not a replacement for the Factory SQLite catalog, immutable mail
evidence, or GBrain. Candidate notes may be indexed as untrusted context, but
only approved notes are eligible for CAD consideration or a downstream release
operation. There is no automatic CAD authorization. The projection never
sends network requests and rejects
symlinks, path escapes, remote contexts, dangling links, duplicate IDs, and
malformed frontmatter.

The implementation is a small SHINRAI-owned adapter for the open Vault-LD
format. It keeps the upstream specification and Apache-2.0 attribution in
product documentation rather than pretending the open format is SHINRAI IP.

## CLI

```text
python knowledge-vault/shinrai_knowledge_vault.py export VAULT OUT
python knowledge-vault/shinrai_knowledge_vault.py import DATA_TTL DEST
python knowledge-vault/shinrai_knowledge_vault.py gbrain VAULT NAMESPACE OUT_JSONL
```

`gbrain` emits an indexing contract only. The Node-owned GBrain client remains
the sole production writer and must apply the namespace and approval filters.
