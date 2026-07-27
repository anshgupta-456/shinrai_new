"""Health: the probe builders and the registry that rolls them up.

The interesting behaviour is not the aggregation — it is what happens when a probe
misbehaves. A component that hangs, raises, or answers with free text must still
produce a bounded, structured, content-free answer, because the health surface is what
an orchestrator uses to decide whether to keep this process alive. A health endpoint
that can hang is worse than none: it turns "is the runtime wedged" into a question that
also wedges.
"""
