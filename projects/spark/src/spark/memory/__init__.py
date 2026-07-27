"""Memory: the budget authority, the KV arithmetic, and the leases that bound both.

GPU-independent by construction. Nothing in this package imports CUDA, torch or a
serving engine, and a CI contract keeps it that way. That is not a Phase 1 compromise:
the arithmetic and the accounting are where the design decisions live, and they are
worth being able to test exhaustively without a device.
"""
