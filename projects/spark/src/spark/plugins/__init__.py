"""How a runner is reached, and whether it conforms.

Keeps transport — in-process versus out-of-process — out of the model manager: the
manager deals in the ``ModelRunner`` Protocol, and only the adapters here know the
wire.

The conformance suite is not optional. There are no trusted runners.
"""
