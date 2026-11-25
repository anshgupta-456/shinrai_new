"""shinrai_gbrain — GBrain v1 (degraded-mode RAG), SHINRAI's ns-gated brain.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""

import os as _os

# Before anything imports numpy: OpenBLAS reserves memory for one thread per core when it loads (~500 MB committed on a
# 16-thread laptop, measured 2026-11-08 — most of what GBrain held), and the only BLAS work here is one matrix-vector product
# per search batch, which is memory-bound: one thread was as fast. A deployment that wants more sets it itself.
_os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

__version__ = "0.1.0"
