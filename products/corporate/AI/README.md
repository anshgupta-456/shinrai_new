# Corporate AI

This surface exposes the shared SHINRAI agent runtime, product-scoped GBrain,
document ingest, and meeting ASR. Product and tenant namespaces are runtime
security boundaries; they are not inferred from these filesystem links.

Agent tasks route explicitly to three Shinrai Design skills: grounded Corporate
knowledge, approval-gated communication/calendar drafting, and meeting
preparation/minutes. Unknown task identifiers fail closed.
