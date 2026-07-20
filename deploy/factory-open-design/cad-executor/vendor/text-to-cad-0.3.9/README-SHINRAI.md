# Shinrai read-only text-to-cad capsule

This directory contains an immutable, selectively vendored subset of
`earthtojake/text-to-cad` 0.3.9. Shinrai Factory uses it only after its own
isolated, approval-gated CadQuery executor has produced a STEP file. The
vendored `cadpy` reader reopens that STEP file through OCCT and derives a
bounded topology summary, proving that the exported artifact is independently
parseable, contains exactly one positive-volume solid, and preserves every
requested through-hole. A separate mesh gate reopens the displayed STL and
requires one connected, watertight, consistently wound component with matching
bounds and volume. Normal product UI identifies this validator as Shinrai CAD;
upstream identity remains here and in the dedicated legal/provenance record.

The source capsule deliberately excludes the upstream Python generator,
viewer server, browser automation, cloud/network features, and fabrication
integrations. The Shinrai agent still writes only the typed
`.factory/cad-request.json`; it cannot execute Python or authorize CAD output.
The executor also pins its official Python base image and installs its complete
CadQuery/OCCT dependency graph from a SHA-256 hash lock.

See `PROVENANCE.json` for the exact source commit, archive digest, imported
file hashes, and excluded surfaces. The upstream MIT notice is preserved in
`LICENSE`.
