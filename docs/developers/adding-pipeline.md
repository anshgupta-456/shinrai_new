---
title: Adding a Pipeline
tags:
  - developers
  - pipelines
---

# Adding a Pipeline

"Pipeline" in SHINRAI means a multi-stage data flow with a validated intermediate
representation and explicit failure semantics — the [Factory pipeline](../pipelines/factory.md)
and [RAG pipeline](../pipelines/rag.md) are the two archetypes. This page distills what
they share into a recipe.

## The SHINRAI pipeline shape

```mermaid
graph LR
    IN[untrusted input] --> G[fail-closed guards]
    G --> DET[deterministic stage first]
    DET --> CAND[(candidate IR)]
    CAND --> AI[model stage always looks]
    AI --> CONV[validating converter<br/>lenient → strict]
    CONV --> IR[(validated IR / contract)]
    IR --> V[verify gate]
    V -->|ok| OUT[deterministic consumers]
    V -->|fail| CLAR[ask a human<br/>never guess]
```

Five properties every pipeline here must have:

1. **A strict, versioned interchange** between stages (SketchIR + its JSON schema; the
   frozen ingest contract). Model output never crosses a stage boundary unvalidated.
2. **Deterministic-first, then the model looks**: Pipeline A produces a candidate IR
   first. Every drawing still reaches the vision model. There is no skip-score and no
   confidence gate that lets A finish the job alone.
   A's read is kept only when it out-verifies a failed or worse model read.
3. **Explicit failure taxonomy**: every stage declares fail-closed vs fail-soft per
   lane, and "unsure" terminates in a human question (`needs_clarify`,
   `OcrUnavailable 503`) — never a silently wrong output.
4. **Honest degradation flags**: when a lane is skipped, say so in the response
   (`dense_used`, `rerank_used`, `ocr_used`).
5. **An eval harness from day one**: golden inputs + scored outputs + a threshold gate
   (the 14-fixture sketch gate; the 0.907 bigram-recall gate).

## Recipe

1. **Write the contract first.** Define the IR/response schema (Pydantic or a frozen
   JSON contract), its validation invariants, and which keys are frozen vs additive.
   If the decision is structural, record it as an [ADR](../adr/README.md).
2. **Place the stages.** Deterministic kernel code lives in a plain library (the
   `factory_kernel` pattern, no LLM imports); model calls live in their own module with
   a normalizing converter; heavyweight/licensed executors become
   [sidecars](adding-service.md).
3. **Orchestrate asynchronously** if any stage is slow: `POST → 202 + id`, background
   task, status polling, orphan reaping on restart (the `JobRecord` +
   `_fail_orphaned_jobs` pattern), idempotency keys for retries.
4. **Define the human loop**: what a `needs_clarify`-style stop looks like, and how the
   operator's correction re-enters the pipeline (`PATCH …/ir` re-verify/re-emit).
5. **Build the eval before shipping**: goldens in an `eval/` dir, a runner script, a
   numeric gate wired into the workstation verify scripts, and a row in
   [Evaluation → Benchmarks](../evaluation/benchmarks.md).
6. **Document it**: a page under `docs/pipelines/` (data flow + degrade table +
   example), nav entry, cross-links.

## Anti-patterns (each one already caused a real bug here)

- **Trust-and-forward model JSON** → the "Height: 340 → solid cube" class of bug;
  always normalize + validate (`sanitize_plate_extrude` exists because of this).
- **One emitter updated, others forgotten** → artifacts drift; add IR features to all
  consumers in one PR.
- **Silent lane skips** → an operator can't trust a result that doesn't disclose its
  degradation.
- **Widening a frozen contract "just this once"** → downstream parsers break invisibly;
  additive keys only.

## Related

- [Factory pipeline](../pipelines/factory.md) · [RAG pipeline](../pipelines/rag.md) — the archetypes
- [Adding a Service](adding-service.md) · [Testing](testing.md)
- [ADR-0002: SketchIR](../adr/0002-sketchir-intermediate-representation.md) — the canonical contract story
