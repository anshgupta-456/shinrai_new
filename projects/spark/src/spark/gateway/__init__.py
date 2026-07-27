"""The only module that knows about HTTP.

Owns parsing, identity, limits, and error mapping. Everything beneath it is
transport-agnostic, which is what makes a future gRPC or MCP surface additive rather
than a rewrite.
"""
