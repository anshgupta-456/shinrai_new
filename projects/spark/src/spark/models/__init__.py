"""Model identity: what exists, which alias points where, and what state each is in.

A control-plane concern, deliberately separate from *running* a model. Conflating
the two is how model-specific logic leaks into the runtime and how the plugin
boundary stops being real.
"""
