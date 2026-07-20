# STEP-first quality gate

Use this checklist before writing the typed Factory CAD request.

## Evidence brief

- Select exactly one part from the completed drawing review.
- List every visible profile edge, hole, and required dimension for that part.
- Cite the page and visible callout for each value.
- Record an explicit formula for any symmetry-derived coordinate.
- Stop if a visible feature, thickness, placement, or scale remains unresolved.

## Geometry integrity

- Produce one connected constant-depth extrusion only.
- Use a simple, non-self-intersecting outer profile.
- Keep every circular hole fully inside the profile.
- Do not allow holes to touch or overlap.
- Do not approximate an unsupported bend, fillet, chamfer, thread,
  counterbore, countersink, assembly, or hidden feature.

## Authority boundary

The agent writes only `.factory/cad-request.json` through the declared typed
operation. It does not execute geometry code or generate CAD artifacts. A human
must re-enter the Factory password before a hash-bound, single-use approval can
reach the isolated executor.

## Post-export validation

The executor treats STEP as authoritative and STL as a viewing derivative. It
reopens the STEP through the selectively vendored, read-only Shinrai CAD
validator and rejects the result unless all of these match the original solid:

- exactly one valid positive-volume solid;
- topology with faces and edges;
- every requested through-hole at its exact global position, radius, axis, and depth;
- bounding box on all three axes;
- volume within the fixed tolerance;
- exact STEP and derivative artifact digests;
- an independently parsed STL with one connected, watertight, consistently
  wound component whose bounds and mesh volume agree with the request and STEP.

The generated result remains `draft_non_manufacturing`. Upstream implementation
identity and its MIT notice live only in the dedicated legal/provenance capsule;
normal product UI identifies the capability as Shinrai CAD and Built by Shinrai.
