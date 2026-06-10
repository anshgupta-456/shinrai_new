"""shinrai — the SHINRAI overlay package on the vendored hermes runtime.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Holds the soul (SOUL.md), personas, the moat signer shim, and the MINT-ONLY
write tools (tools/). Loaded by the vendored model_tools.py discovery hook
(see agents/hermes/VENDOR.md). Nothing in this package performs a side
effect — every write mints an HMAC approval draft that only Core's verified
POST /agent/approve can land.
"""
