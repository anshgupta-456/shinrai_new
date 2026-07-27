"""Wire models: what enters and leaves over HTTP.

Kept separate from the domain vocabulary in ``common`` so the wire format can evolve
without reshaping the runtime, and so no internal type is ever serialised by
accident.
"""
