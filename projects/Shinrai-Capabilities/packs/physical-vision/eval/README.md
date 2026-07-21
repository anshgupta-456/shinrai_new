# Shinrai Physical Vision evaluation

This suite is an evaluation gate, not product admission. Generate the deterministic smoke sources with
`python3 eval/generate_fixtures.py --output <staging>/sources`, mount the tracked `eval/cases.json` at
`/evaluation/cases.json`, mount sources read-only at `/evaluation/sources`, and run the fixed evaluator entrypoint.
The report contains receipts and scores only; it does not persist source pixels or prompts. Passing this synthetic suite
does not prove Japanese handwriting, metric 3D reconstruction, CAD correctness, or manufacturing safety. Those require
separate, product-local held-out evidence and human review.
