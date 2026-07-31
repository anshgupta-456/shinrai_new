"""Plugin sources — where a manifest's bytes come from.

One package rather than one module, because the set is open by design: Phase 1 §Q3 specified
the filesystem source as the Phase 1 answer and an OCI source as a later addition *behind the
same protocol*. The schema and the five-method ABI are identical under every source, which is
what makes adding one a class rather than a redesign.
"""

from spark.models.sources.oci import (
    LayoutBlobStore,
    OciBlobStore,
    OciPluginSource,
)

__all__ = ["LayoutBlobStore", "OciBlobStore", "OciPluginSource"]
