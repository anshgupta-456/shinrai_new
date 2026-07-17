# Shinrai Models inference service

Built by Shinrai. This directory is the reproducible source boundary for the
shared physical inference appliance. Product editions never share sessions,
memory, credentials, or prompts; each talks through its own stateless proxy.

The production engine is the latest qualified TurboQuant fork revision pinned
in `runtime.lock.json`, built for the RTX 6000 Ada (`sm_89`). vLLM 0.25.1 is
recorded as evaluated but non-production because its Gemma 4 + TurboQuant path
requires a Triton attention backend not admitted on this Ada appliance.

The active model remains the byte-attested `shinrai-genius` Gemma 4 26B-A4B
artifact. A newly published weight revision is never promoted merely because a
runtime is newer: tokenizer load, text, Japanese, tool call, vision, TurboQuant
KV, retrieval, soak, and edition attestation gates must all pass first.
