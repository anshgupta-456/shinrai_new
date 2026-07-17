"""shinrai-ingest — the doc-ingest sidecar (:8209), the bbox TRUST spine.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社.
Built exactly to docs/INGEST-PLAN.md. The sidecar parses; it NEVER embeds,
NEVER writes the brain, NEVER egresses (Node owns embedding + ns-gated
writes). Ingest is DATA/READ class: it mints no ApprovalActionKind.
"""

__version__ = "0.1.0"
