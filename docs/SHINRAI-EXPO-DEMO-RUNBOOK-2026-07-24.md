# SHINRAI Expo Demonstration Runbook — 2026-07-24

Status: accepted on the RTX 6000 Ada WSL2 appliance

## 1. Accepted release

The live demonstration runtime is immutable root
`b271258b7d4bff407daa8aff89a55e7817e5844f`.

Its admitted product sources are:

| Component | Commit |
|---|---|
| SHINRAI Design | `2b9b7034de7da3fddf222b6950405bc41d76b3f5` |
| SHINRAI Corporate | `f4a1cfde01ce9fc848e9844c9bf1af4a3e867528` |
| SHINRAI Education | `c7724cea3f75e8ba8f8560ed324f89631c9ff4bd` |
| SHINRAI Factory Edition | `e357416e763353b03890504dc0a2003f0011658b` |

The accepted stress harness is
`80d5761ad48dbac22ecf822eebe79a066abac0ae`. It is test-only and does not
change the deployed runtime.

The model contract remains the exact production 26B artifact:

```text
parallel slots:        20
context per slot:      32768
continuous batching:  enabled
KV policy:             unified
artifact digest:       sha256:317f480f04bd37917d52310e71ae216a4ee241823612b5835fc8bf8024f3a000
```

## 2. Synthetic demo profile

All expo records are synthetic and live under `deploy/expo-demo/`.

- Corporate: two meeting summaries, decisions and action items, one mail
  draft, and one calendar draft.
- Education: one bilingual AI-safety course and exam plus two pseudonymous
  grading sets.
- Factory: two local OBJ assets with drawing/engineering review findings.
  Both assets are marked `draft_non_manufacturing`; the profile grants no
  manufacturing or machine-control authority.

Validate the package before every event:

```bash
node ops/verify-shinrai-expo-demo.mjs
node --test ops/tests/expo-demo.test.mjs
```

Never replace this seed with real client, student, employee, mail, calendar,
meeting, drawing, or credential data for a public demonstration.

## 3. Operator preflight

1. Confirm the deployed root, product pins, model artifact, and launch-command
   digests against the signed runtime attestation.
2. Confirm the model lease is fresh and the 20 slots report one 32,768-token
   context each.
3. Confirm every required container is healthy and reboot policy is
   `unless-stopped`.
4. Run route/theme, authenticated agent, and product journey smokes.
5. Confirm free disk space, backup generation, GPU temperature, power, and
   memory before admitting attendees.
6. Open the Superapp through its approved HTTPS hostname. Do not expose model,
   product database, Docker, or internal candidate ports to the venue LAN.

The accepted post-merge evidence is:

```text
/home/dev/.shinrai/expo-evidence/b271258b/post-merge-smoke.log
/home/dev/.shinrai/expo-evidence/b271258b/post-merge-smoke.status
```

It proves all Corporate, Education, and Factory routes, shared SHINRAI chrome,
disabled Education communication surfaces, cross-product replay protection,
real Corporate and Education ACP turns with persisted artifacts, approval
journeys, and the Factory launcher/browser-origin boundary.

## 4. Recommended ten-minute narrative

1. Sign in once and show the three product memberships.
2. Open Corporate, summarize the synthetic launch meeting, and create mail and
   calendar drafts. Emphasize that external effects remain approval-gated.
3. Switch to Education without signing in again, review the synthetic exam,
   and approve a grading and exam-publication workflow.
4. Switch to Factory, inspect one local OBJ asset and its review finding.
   Show the `draft_non_manufacturing` classification.
5. Return to Corporate to demonstrate that the umbrella session persists while
   the product assertion, project, routes, and data boundary change.
6. Show the local inference slot and appliance health view, then state that no
   customer prompt or artifact left the appliance.

The mode switch preserves the umbrella session only. Every product entry mints
a short-lived Ed25519 assertion scoped to that product; it does not reuse a
sibling product token or mount a sibling database.

## 5. Twenty-session acceptance

The final accepted run completed:

| Metric | Result |
|---|---:|
| Isolated platform sessions | 20 |
| Unique projects | 20 |
| Product-scoped assertions | 20 per product |
| Mode switches | 60 |
| Real local inference turns | 20 |
| Successful workers | 20 / 20 |
| Retry attempts | 0 |
| Failures | 0 |
| Wall time | 233,906.01 ms |
| Worker latency p95 | 229,561 ms |
| Model slots | 20 × 32,768 |
| Stable post-run GPU memory | 20,156 MiB / 49,140 MiB |

Evidence:

```text
/home/dev/.shinrai/expo-evidence/b271258b/mode-switch-stress-accepted.json
SHA-256 9155dd4e319a678b24a4bc6118382fedac16e465953c9a114b0b674ccd20e9d6
```

The expo credential intentionally represents one demo principal. Fair
admission therefore preserves the configured two-active-turn per-product cap
instead of bypassing it for a benchmark. The platform test
`HTTP host queues twenty turns and preserves signed-subject fairness` separately
proves that 20 distinct signed subjects can occupy all 20 admitted turns while
one subject remains capped at two.

To repeat the acceptance on an immutable release checkout, load the protected
candidate environment through the operator boundary and run:

```bash
SHINRAI_EXPO_CLIENTS=20 \
SHINRAI_EXPO_TIMEOUT_MS=600000 \
SHINRAI_EXPO_RUNTIME_ROOT_SHA=<deployed-root-sha> \
SHINRAI_EXPO_OUTPUT=<evidence-directory>/mode-switch-stress.json \
node ops/ws-expo-mode-switch-stress.mjs
```

The harness allows one bounded retry only for retryable HTTP 502, 503, or 504
responses. The request is a draft-only, idempotent demo action. The report
records every attempt and retried worker; acceptance requires 20 successful
workers and no session, project, assertion, or mode-count mismatch.

## 6. Failure policy

Stop the demonstration and preserve evidence if any of these occur:

- authentication, assertion scope, replay, or membership failure;
- a sibling product route, DNS name, database, or artifact becomes visible;
- model attestation expires or the model process loses GPU access;
- the queue times out, a worker fails after its bounded retry, or slots no
  longer match the release contract;
- a connector attempts an external effect without explicit approval;
- Factory loses its non-manufacturing classification or requests machine
  control;
- the OS reports OOM, sustained swap pressure, thermal throttling, or
  unbounded disk growth.

Do not improvise by weakening auth, increasing timeouts, disabling
attestation, sharing databases, or enabling external connectors on the expo
floor. Restore the last accepted release and rerun the complete smoke gate.

