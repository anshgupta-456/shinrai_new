# AGENTS.md — SHINRAI project brain (REBORN 2026-06-10)
> Producer: **SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社**
> The single source of truth. Read first, every session; write durable facts here, newest at the top.
> One autonomous coding agent + the founder. **Predecessor brain destroyed in the 2026-06-10 wipe —
> this file is its continuation, rebuilt from the surviving agent context + memory.**

> 🔴 **2026-06-22 CODING-LANE OVERRIDE — NO CLAUDE CODE.**
> Founder directive: Claude Code subscription was cancelled. Treat every older instruction that routes
> implementation, review, verification, greploop fixes, or subagent work through Claude Code / Claude Code
> supervisor / Claude-owned coding lanes as stale and overridden. Codex implements and verifies directly
> with available Codex tools, shell, tests, Browser, Computer Use, repo-local scripts, and live deploy proof.
> Keep the quality bar, Greptile discipline where available, deploy+remote-sync rule, and live Browser proof.

---

## 0. RESUME — where things stand

> 🟢 **2026-07-24 PHASE 4 MERGED, EXTRACTED, LIVE-SMOKED, AND 20-SESSION EXPO-ACCEPTED.**
> All five reviewed PRs were merged without deleting their source branches: root #50
> `27bf765fb5ef1c5040a32ea461bb24eedb20400d`, Design #1
> `c868166f4ddee5457cb92b1c7502db43064f0540`, Corporate #1
> `63a2fa23febf0c1447d9fd753cd20780882666bb`, Education #1
> `eabad8a0bcd94d6acf8572044c6f8f6db40f6722`, and Factory #1
> `4df2e9ab35df8cbacea935b195c945113659d077`. Exact live root
> `b271258b7d4bff407daa8aff89a55e7817e5844f` passed every route/theme check, real Corporate and Education ACP
> probes with persisted artifacts, Corporate Mail/Calendar/Meeting approval journeys, Education grading/exam
> approvals, and the Factory launcher/browser-origin boundary. The three standalone extraction stacks passed
> isolated identity/domain SQLite, public-key-only Ed25519 assertion consumption, sibling DNS rejection 18/18,
> restart, backup/restore, and zero-residue cleanup; report SHA-256
> `7b262481f56481bcf484e9703214eba18ef71f8e75119f0df73ad3ee83538a02`. The final expo stress ran 20 isolated
> sessions and projects through 60 mode switches, 60 product assertions, and 20 real local inference turns:
> **20/20 passed, zero retries, zero failures**, 233.91 s wall time, 229.56 s worker p95, and 20 × 32K model slots;
> report SHA-256 `9155dd4e319a678b24a4bc6118382fedac16e465953c9a114b0b674ccd20e9d6`.
> Synthetic Corporate, Education, and non-manufacturing Factory assets, the operator runbook, standalone report,
> and ARM64 DGX Spark admission blueprint are committed. Deployed runtime `b271...` remains distinct from the
> test/documentation harness line; no legacy deletion or external connector send was performed.

> 🟠 **2026-07-24 20-USER INFERENCE ENGINE QUALIFIED; EXACT RELEASE DEPLOYMENT NEXT.**
> A sealed RTX 6000 Ada / WSL2 benchmark ran three 20-client waves (60 requests) against each compatible lane.
> The exact production 26B GGUF on llama.cpp passed 60/60 at `-c 32768 -np 20 --cont-batching --kv-unified`,
> with p95 TTFT 38.14 s, p95 end-to-end 43.84 s, 79.82 output tok/s, and 20,076 MiB peak VRAM.
> vLLM 0.25.1 passed 60/60 on the separate native 12B checkpoint at 0.305 s p95 TTFT, 2.52 s p95 end-to-end,
> 1,029.62 output tok/s, and 47,420 MiB peak VRAM, but remains unadmitted because it is not the production
> multimodal 26B artifact. TensorRT-LLM 1.3.0rc16 recognized Gemma 4 then rejected the weight-only
> compressed-tensors checkpoint before health; its exact 59 GB evaluation image was removed after evidence capture,
> restoring WS root free space from 81 GB to 140 GB. The selected production profile is llama.cpp 20 × 32K
> continuous batching, with configuration-bound artifact digest
> `sha256:317f480f04bd37917d52310e71ae216a4ee241823612b5835fc8bf8024f3a000`.
> Factory's stale package mirror was reconciled to the accepted 140-file runtime and passes parity. Candidate pins:
> Design `ad59065a6cc34e959736c1fc1a896a5c3bae28b3`, Corporate
> `a948e1972a0d21c65dfb58318fe6964d291a1198`, Education
> `1836294ea98e9b705e03b8dc9bcee129a27e9d1e`, Factory
> `fd9b3fe861bbc17b608c9a4adce52cfc82f6c323`. Raw evidence:
> `/home/dev/.shinrai/benchmarks/inference-scaling/20260724T043359Z`.

> 🟠 **2026-07-24 PHASE-2 PRIMARY IDENTITY + FAIR AI ADMISSION FOUNDATION SOURCE-VERIFIED; NOT DEPLOYED.**
> The clean feature line `codex/superapp-foundation-auth-queue` now contains the 2026-07-24 audit/target-architecture
> documents, a shadow versioned primary SQLite identity store (multi-user credentials, memberships, opaque rotating
> sessions, reauthentication/device scaffolds, product-scoped Ed25519 assertions, revocation, and hash-chained audit),
> and a local-only attested AI gateway with bounded hierarchical product/user deficit-round-robin admission, interactive
> reservation, deadlines, cancellation, per-user caps, and aggregate-only capacity/metrics. Corporate and Education
> services are uniformly `restart: unless-stopped` and health-gated; the root adds a reboot-readiness systemd gate,
> `shinrai-genius` restart policy, and a receipt-producing build-cache-only maintenance timer that never prunes images or
> volumes. Exact source pins: root implementation `0183b6ad269164da06d6f29340b685957e9eca72`, platform
> `9aafd09f78f24e43b0adad08e085621c4fcdbfb6`, Corporate
> `ca701493329f748ee52b85fdfdbe860ba6e7a728`, Education
> `49521e284a1cdf41df3c67cc9fd3ec81efb5c940`, Factory
> `1766160984b47b74d9b4f5127765773590cc9468`. GitHub and WS Forgejo branch refs match; draft PRs are open.
> Gates pass: platform **166/166**, Corporate **105/105**, Education **26/26**, Factory identity
> **11 Node + 5 edge + 7 Python**, edition admission, repository locks, capability packs, project layout, candidate
> contracts, reboot readiness, bounded Docker storage maintenance, and exclusive-model switch. The full Factory package
> test still exposes a pre-existing mirror mismatch: eight accepted-runtime files are absent from the Factory edition
> package; this candidate does not absorb that unrelated 80 KB drift. No production DB cutover, dual write, container
> deployment, systemd install, cache prune, public acceptance, or legacy deletion was performed. Next gates are migration
> shadow-read/reconciliation, backend batching benchmark/selection, WS deployment, 20-user load proof, public journeys,
> and an exact-release soak.

> 🟠 **2026-07-22 UNLIMITED-OCR 3B EVALUATION REJECTED; PRODUCTION RESTORED.** The isolated,
> revision-pinned `baidu/Unlimited-OCR` snapshot (`2a06ebf2…`, artifact
> `sha256:df50435345a968e4603a579aac9a1e2fd7a25d98f6c06f6b83a2c814597d308a`) was staged and run through the
> sealed 3-repetition Factory-636 OCR suite in a networkless, read-only evaluator. All three runs completed with
> `strict_output_contract_error` (0/14 fields, 0/3 exact runs), so it is not admitted to any product, route, skill,
> tool, CAD, approval, or release path. The exact report is
> `/home/dev/.shinrai/evaluations/document-ocr/unlimited-ocr/20260721T163342Z-311399/report.json`; its restoration
> receipt confirms Genius, attestation refresh/verify, timer, route/theme, auth, and all journeys passed. The
> evaluator remains quarantined/evaluation-only; production `shinrai-genius` is unchanged.

> 🟠 **2026-07-21 COSMOS3-EDGE PHYSICAL-VISION EVALUATION REJECTED; PRODUCTION FULLY RESTORED.**
> NVIDIA Cosmos3-Edge revision `6f58f6b4c91288838e60b6bcb2cc45d997e961de` was staged as a 54-file,
> 9,198,075,487-byte, hash-attested evaluation artifact with digest
> `sha256:cb8eb86258b9c4bc43e6949dff514f64f4f25fc0d3d68ac83fa4d49310a70b7f`. The pinned BF16
> Transformers reasoner loaded and executed on the WS RTX 6000 Ada, but the sealed 11-case EN/JA, handwriting-style,
> hand-drawn, multi-page, spatial-3D, and mandatory-abstention suite rejected every result at the source-linked reviewer
> contract: **0/11 passed**, all with content-free `contract_output_error`. This does not establish that the upstream
> model lacks native vision ability; it proves the exact release is not plug-and-play safe for Shinrai's auditable agent
> boundary, so it remains an unadmitted, evaluation-only Physical Vision pack with no Factory route, skill, agent, tool,
> CAD, approval, export, release, or machine-control authority. Canonical report:
> `/home/dev/.shinrai/evaluations/physical-vision/cosmos3-edge/20260721T060623Z-2567464/report.json`, SHA-256
> `f27439c94345675fa7a7812c7f08327f99c89b07523a322cb438cee720d797e4`. The evaluator wrapper now distinguishes a
> completed promotion rejection from an interrupted run. Deterministic pack/operations gates pass; production
> `shinrai-genius`, embedding, reranking, signed attestation timer, every public route/theme gate, real Corporate and
> Education Shinrai Build ACP probes, and all three product journeys were restored and passed. Factory was unchanged.

> 🟠 **2026-07-20 PRODUCT-SEPARATED DEMO AUTH BUILT; WS ACCEPTANCE IN PROGRESS.**
> The common demo credential now uses parity without credential-store sharing. The platform gateway retains launcher
> membership/session metadata only; usable, independently salted password hashes and synchronized revocation versions
> live in separate Corporate, Education, and Factory SQLite databases and named volumes. The Corporate Meeting broker
> mounts only platform metadata plus Corporate auth. Factory standalone local-operator auth remains a separate fourth
> boundary and is seeded from the same protected operator secret. Rotation revokes prior platform/product sessions,
> drift in any product store fails the shared login closed, and cross-product assertions remain non-replayable. Source
> gates pass: Shinrai Design **142/142**, Corporate **103/103**, Education **24/24**, Factory package/identity/runtime
> parity, candidate/backup/retirement operations **71/71**, Bash syntax, repository diff checks, and edition validation.
> The WS must receive the exact committed platform/edition pins, protected credential files, identity-volume migration,
> public three-product login proof, and a new exact-release soak before any legacy retirement action.

> 🟠 **2026-07-20 LEGACY RETIREMENT AUTHORITY v2 HARDENED; SOURCE-VERIFIED, WS REDEPLOY PENDING.**
> The deletion audit found the v1 founder signature did not bind the exact root/platform/model release or the actual
> soak artifact. The v2 acceptance and readiness contracts now bind the public URL, root SHA, platform SHA,
> `shinrai-genius` artifact digest, exact public-acceptance report, exact soak evidence, fresh inventory, target allowlist,
> and pinned Ed25519 authority. Operational retirement commands reject tracked/submodule drift. Founder authorization is
> a detached-signature handoff: the WS prepares canonical signing bytes but never receives a private key. The destructive
> executor re-verifies the live chain before removal, checks Factory byte/count/dependency invariants before and after
> every individual deletion, proves all legacy targets absent, and writes a v2 receipt only if Factory is unchanged.
> Adversarial release/soak/readiness swaps, forged signatures, live legacy drift, and mid-delete Factory drift fail closed.
> Local focused retirement gates pass **41/41** and the complete operations suite passes **168/168**. This changes the root
> release, so the accepted `dd44eb9b...` soak must be preserved as superseded; after this candidate is committed, synced,
> deployed, and publicly re-accepted, a new exact-release 24-hour soak must begin. No legacy deletion was performed.

> 🟠 **2026-07-20 TWO-SLOT SHINRAI GENIUS CONTRACT CORRECTED TO TRAINED CONTEXT; WS REDEPLOY PENDING.**
> Final public acceptance exposed a real multi-product latency defect: a recovered long-running Factory turn occupied
> the sole 256K llama.cpp slot, so a valid Corporate Shinrai Build ACP turn queued behind it and Cloudflare returned
> 524. The model, skills, and ACP boundary were healthy; the shared physical inference plane lacked concurrent service
> capacity. Live slot metadata from the upgraded llama runtime proved `-c 524288` was interpreted per slot and extended
> each slot beyond Gemma's 262144-token training context. The contract is corrected to `-c 262144 -np 2 --kv-unified`,
> providing two concurrent full 256K contexts (524288 aggregate) from the same immutable Gemma 4 weights while all
> product proxies, sessions, memory, credentials, and data remain isolated. The serving configuration is explicit as
> 262144 per slot / parallel 2, and the resulting exact model-artifact digest is
> `sha256:51ff5654bb2f6c152fbf9155d16a4e489c2639809c48b7f0d6372d474133013b`. Platform commit
> `70632585199f8e2b3edb5308689238f45197e70b`; edition commits: Corporate
> `64eb745a4e4475b5c1b2c6e81806ad798d1c8126`, Education
> `2275709b49de17e28963be27adb1550176b9dbf6`, Factory
> `15e8b999c2f50790ec9be4572f909805956aae60`. Source gates pass: Platform **139/139**, Corporate **103/103**,
> Education **24/24**, Factory package/identity/runtime parity, root model/agent/soak gates **57/57**, Factory deploy
> contract **26/26**, exclusive-model switch, repository lock, capability-pack registry, Bash syntax, and diff checks.
> Next gate is WS model restart plus two simultaneous real-product turns, followed by full public route/theme, ACP,
> journey, and exact-release soak proof. Legacy Corporate/Education state remains untouched.

> 🟢 **2026-07-19 SHINRAI AGENT UX GATE ADDED; WS VERIFIED, NO RUNTIME REDEPLOY NEEDED.**
> Factory’s live image already contains the Codex-style Shinrai Build markers (`shinrai-work-trace`,
> `run-error__shinrai-receipt`, `Diagnostic packet`, and safe tool-failure copy), so the 2026-07-18 screenshot reflects an
> old/browser-history view or pre-refresh authenticated state rather than the current compiled bundle. To prevent future
> attestation/source drift, `ops/ws-factory-open-design-deploy.sh` now defaults the patched upstream web build to no-cache
> and hard-fails unless both the built upstream image and running Factory container contain the Codex-grade agent UI
> markers. Mac, WS, GitHub, and WS Forgejo are aligned at root `fe0a1645a2769c60a13161651bd26ddadc73300b`; Factory edition
> pin/lock is `8f18c49c4de9b14d1cd82e4ce52575592b55334d`. Gates pass: Factory deploy contract 26/26, runtime attestation
> 3/3, repository pins, capability packs, agentic chat profiles, and live Factory compiled-marker check. The in-app browser
> was unauthenticated at `/corporate`, so authenticated visual proof still requires a signed-in browser refresh.

> 🟢 **2026-07-19 PUBLIC HTTPS THREE-PRODUCT SMOKE PASSED; RETIREMENT STILL SOAK-BLOCKED.**
> After the `fc15531a` candidate deployment and `dcd2323a` status-record commit, the actual public URL
> `https://shinrai.shristyverse.com` passed route/theme, auth+agent, and product-journey smokes, not just loopback
> Host-header checks. Verified through public HTTPS: every Corporate and Education manifest route returns Shinrai shell
> chrome, Factory routes have no public legacy branding, Education communication routes/API return 404, cross-product
> replay returns 401, Corporate/Education Shinrai Build probes return `runtime=shinrai-build-acp` with `Built by Shinrai`,
> Corporate Mail/Calendar approval drafts and Meeting summary/minutes writeback work, Education grade/exam approval
> journeys work, and Factory launcher/browser-origin boundary works. Fresh WS retirement evidence:
> `/home/dev/.shinrai/retirement-evidence/preflight-postdeploy-20260719T025602Z.json` and
> `/home/dev/.shinrai/retirement-evidence/quarantine-plan-postdeploy-20260719T025602Z.json`. The quarantine plan contains
> 26 moves, 1 symlink-aware final-retirement item, and plan hash
> `sha256:d0db07edb8146863e5ad7a5a20aa86475b30509ef08916a1a3794e832959fc12`; it is blocked only by the 24-hour soak,
> which completes at **2026-07-19T10:10:04Z**. No quarantine apply or deletion was performed.

> 🟢 **2026-07-19 SHINRAI BUILD / CODEX-GRADE AGENT PROVENANCE DEPLOYED + VERIFIED.**
> Mac, WS, GitHub, and Forgejo are aligned on root branch `codex/factory-project-workflow-hardening` at
> `fc15531a04bcfe5044294f3cb8ccf81f9d65e489`. Shinrai Design core is pinned at
> `e14a8ffd6e551f5005c26df018cbda93f1eaa7f4`; Corporate `201f8afa...`, Education `c992827d...`, and Factory Edition
> `a49fe610...` are pinned in `deploy/shinrai-design/repositories.lock.json`. Every declared platform/edition agent
> definition now must carry Shinrai attribution and fail closed on public `Open Design` branding; the root agentic-chat
> validator and Shinrai Design edition verifier enforce it. Factory accepted runtime was redeployed first, then the unified
> Shinrai Design candidate was redeployed at `http://127.0.0.1:3210` with platform SHA `e14a8ffd...`; running Corporate and
> Education agent-runner containers now use the new platform SHA. Verified: Shinrai Design **135/135**, Corporate
> **103/103**, Education **24/24**, Factory Edition package/identity tests, root agentic-chat/profile/capability/repository/
> layout gates, WS source gates, Factory deploy **205/205** + model contracts, route/theme smoke for all
> Corporate/Education/Factory pages, auth+agent probe for Corporate/Education (`shinrai-build-acp`, `Built by Shinrai`),
> and product journey smoke with connector writes disabled (Corporate mail/calendar approval drafts + meeting
> summary/minutes writeback, Education grade/exam approvals, Factory launcher/browser-origin boundary). In-app browser
> verified public Factory login shows Shinrai Design / SHINRAI Factory / Built by Shinrai and no public legacy branding.
> Corporate/Education legacy deletion remains **blocked** until the full 24-hour soak completes and a fresh destructive
> preflight passes; do not wipe early.

> 🟢 **2026-07-19 SHINRAI CAPABILITY PACK REGISTRY IS MACHINE-GATED; LEGACY WIPE STILL SOAK-BLOCKED.**
> Added `deploy/shinrai-design/capability-packs.json` plus `ops/verify-shinrai-capability-packs.mjs`.
> The registry defines 12 reusable Shinrai packs — Files, Knowledge, Memory, Approvals, Mail, Calendar, Meeting,
> Grading, Exams, Drawing Review, Engineering Review, and CAD — with product admission, native UI surface,
> restricted MCP facade, approval actions, storage/network isolation, source boundary, legal records, and acceptance
> journeys. Product bundles now admit packs by immutable `pack_digest`, not by floating name. The verifier rejects
> missing/escaping/symlinked source boundaries, Education communication-pack admission, MCP external effects that are
> not draft-only and approval-gated, Factory CAD without fresh re-authentication and one-use approval, and normal UI
> branding that allows `Open Design`. Mac and WS checks passed: capability-pack verifier, focused Node tests **24/24**,
> repository lock, agentic-chat profile, project-layout, public route/theme smoke, public auth+agent smoke
> (`corporate-agent=200`, `education-agent=200`, `runtime=shinrai-build-acp`), and public journey smoke across
> Corporate Mail/Calendar/Meeting approvals, Education grade/exam approvals, and Factory launcher/browser-origin
> boundary. WS source checkout is aligned through the capability-pack commits; no container deployment or data mutation
> was required. Fresh retirement preflight remains blocked only by the active 24-hour soak until
> **2026-07-19T10:10:04Z** plus the explicit quarantine/wipe gates; old Corporate/Education resources are still intact
> and Factory guard resources are still running.

> 🟢 **2026-07-18 SHINRAI AGENT RUN CARDS MOVED CLOSER TO CODEX PRESENTATION; LIVE VERIFIED.**
> Founder compared Codex and the live Factory Shinrai agent side-by-side and asked to make Shinrai Agent closer to Codex.
> The remaining gap was the persisted failed-run card: even after response sanitization, `ChatPane` could still show a raw
> log-style error source for old/new failed runs. Fixed in both surfaces. Shared Shinrai Design overlay now sanitizes the
> run card through the same Shinrai Build presenter, shows a compact R-D-P-A-V-F receipt, and renames the raw source area
> to a bounded diagnostic packet. Factory standalone patch stack added `0025-factory-codex-grade-run-card.patch`, with an
> exact 0001-0025 attestation inventory; the run card now shows `Shinrai Build · shinrai-genius · ACP · product-scoped`,
> six Codex-like work phases, and no visible terminal control text, session IDs, `tool_error`, or legacy product-name
> diagnostics. Platform commit `e0e1793e59313c005243312f75ea4a31207189f6`; edition contract bumps:
> Corporate `23fed4171c94dedfb06cfb07a397a2c573ddeb54`, Education
> `fb1f368b3e2a1bb8c2d3b829ed3fa9f3287512ce`, Factory `f52d0a6199582be81c6b5b342cd05a53d363042d`;
> superproject source/deploy candidate `e4d6ce60da2730ec5bf2dd84a3c9b27f9ac552f8`. Verification:
> Factory deploy/attestation contract **29/29**, Shinrai Design native workspace **15/15**, route-theme/legacy retirement
> guard tests **31/31**, edition suites Corporate **103/103**, Education **24/24**, Factory Node/platform/auth **8+5+7**,
> repository lock verifier PASS, project-layout PASS, Bash syntax and diff checks pass. WS Factory redeploy attests root
> `e4d6ce60da2730ec5bf2dd84a3c9b27f9ac552f8`, patch stack digest
> `sha256:ec2f1605b557e9560f57e477e26930690a4815203f15d25f29dda791e757c3e4`, Grok Build source
> `8adf9013a0929e5c7f1d4e849492d2387837a28d`, and `shinrai-genius`
> `sha256:ed5614461538200943b0a5cf02e0890dcc22aea1de1eb3df1fe421d16ffd0a70`. Shared candidate deploy is ready on
> `http://127.0.0.1:3210`; Cloudflare remained unchanged and old Corporate/Education data was untouched. Public live
> verification passed: route/theme, auth+agent probe (`corporate-agent=200`, `education-agent=200`,
> `runtime=shinrai-build-acp`), and full product journey smoke across Corporate Mail/Calendar/Meeting approvals,
> Education grade/exam approvals, and Factory launcher/browser-origin boundary. In-app Browser unauthenticated Factory
> login DOM verifies `Shinrai Design`, `SHINRAI Factory`, `Built by Shinrai`, and no `Open Design`; authenticated
> Corporate/Education browser visual proof still requires operator sign-in in that browser.

> 🟢 **2026-07-18 NATIVE MODULE CHROME PARITY FIXED; PUBLIC ROUTE/THEME + ACP + JOURNEY SMOKES PASS.**
> Founder screenshot compared Codex on the left with Shinrai Agent on the right; gap was not only Factory chat prose.
> The new public route-theme gate initially caught real parity defects: Corporate Mail/Calendar/Meeting/Approvals and
> Education Grading/Exams/Approvals loaded native pages without consistent Shinrai Design provenance, Shinrai Build
> identity, or R-D-P-A-V-F work-loop markers. Fixed in `SHINRAI-DESIGN` by injecting bounded same-origin Shinrai chrome
> into proxied native module HTML while leaving APIs/assets untouched, and by updating the self-contained Approvals
> surface. Platform commit `22773fe7a48791ca9b3de6f5851b02372dd90a4e`; edition contract bumps:
> Corporate `02a59bd9e842fab76fc28a247f7080d8ede07cf0`, Education
> `0ec7ef907559ffaf536623dba5acdce7d8a9b8f5`, Factory `2413af765755168acbe6221cde0199c403df72ec`;
> superproject `ebdd1d340c3f22ddcb5e2d4d7547e5f2f2b4864b`. GitHub and WS Forgejo are aligned. WS deployment required
> refreshing the accepted Factory runtime first; Factory now attests root `ebdd1d340c3f22ddcb5e2d4d7547e5f2f2b4864b`
> with Grok Build source `8adf9013a0929e5c7f1d4e849492d2387837a28d` and `shinrai-genius`
> `sha256:ed5614461538200943b0a5cf02e0890dcc22aea1de1eb3df1fe421d16ffd0a70`. Public live verification passed:
> new `ops/ws-shinrai-design-route-theme-smoke.sh` across every Corporate/Education manifest route and Factory route,
> `ops/ws-shinrai-design-auth-smoke.sh` with `SHINRAI_DESIGN_AGENT_PROBE=1` (`corporate-agent=200`,
> `education-agent=200`, `runtime=shinrai-build-acp`), and `ops/ws-shinrai-design-journey-smoke.sh` across Corporate
> Mail/Calendar/Meeting approvals, Education grade/exam approvals, and Factory launcher/browser-origin boundary.
> In-app browser is currently at `/factory/login` and visibly shows `Shinrai Design`, `SHINRAI Factory`, and
> `Built by Shinrai`; authenticated Factory chat visual proof still requires user sign-in in that in-app browser.

> 🟢 **2026-07-18 MODEL-ATTESTATION REFRESH RACE CLOSED; POST-TIMER PUBLIC SMOKES GREEN.**
> The root-owned model lease timer was active, but manual/direct `ops/ws-model-runtime-attestation.sh refresh` could
> interleave with the timer wrapper and remove `runtime-attestation.json` during the wrapper's verify phase. Fixed by
> adding the same `refresh.lock` acquisition to the direct attester and having `ops/ws-model-runtime-attestation-refresh.sh`
> hold the lock across both refresh and verify via `SHINRAI_MODEL_ATTESTATION_LOCK_HELD=1`. Commit
> `9ffa7c874695413f4e414c5337528d14a8068266` is pushed to GitHub and WS Forgejo and bundle-synced to WS. Verification:
> Mac and WS attestation tests **8/8**, bash syntax OK, the actual systemd timer cycle at **2026-07-18T11:48:16Z**
> minted a new lease expiring **2026-07-18T12:03:16Z**, then completed live Docker inspect verification and logged
> `fresh signed lease is atomically published; proxies reload it on every request`. Corporate/Education model proxies
> reloaded the lease and returned health 200 with serving digest
> `sha256:6efab57b7f3cfb5cc3e598d71e9d4c4c7ee6c4dd434db963dd8d4ebaffd277e0`. Post-timer public smokes passed:
> `ops/ws-shinrai-design-auth-smoke.sh` with `SHINRAI_DESIGN_AGENT_PROBE=1` and
> `ops/ws-shinrai-design-journey-smoke.sh` across Corporate, Education, and Factory.

> 🟢 **2026-07-18 SHINRAI BUILD MODEL-PROXY ATTESTATION FAULT FIXED; PUBLIC THREE-PRODUCT JOURNEYS PASS.**
> Corporate/Education Shinrai Build ACP turns were timing out because Grok retried sampler calls after the product
> model proxies returned retryable `503 model_runtime_attestation_expired`. Root cause was not Grok, UI, or
> `shinrai-genius`: the signed runtime lease was fresh on disk only after refresh, but the running proxies still expected
> stale serving config digest `sha256:173336646a59407c621cc825ef531804c771347e74da1faeabe62b4239c93a86`; the current
> attested serving digest is `sha256:6efab57b7f3cfb5cc3e598d71e9d4c4c7ee6c4dd434db963dd8d4ebaffd277e0`. Refreshed and
> verified the 26B runtime lease, recreated only Corporate/Education model-proxy containers, then patched
> `SHINRAI-DESIGN` so `/health` stays fail-closed with 503 while `/v1/chat/completions` returns non-retryable HTTP 424
> for unavailable/expired attestation, preventing future four-minute Grok retry hangs. Commits: `SHINRAI-DESIGN`
> `c19a89917c766b495daba0f40662dc9236a4ad2f`, superproject
> `54a6cdc0e4779c932cbdc0d2970029fed6884b02`; both pushed to GitHub and bundle-synced to WS. WS rebuilt
> `shinrai-model-proxy:823769e48f2a` from the patched source and recreated only
> `shinrai-corporate-model-proxy-1` / `shinrai-education-model-proxy-1`. Verification passed: model-proxy + native
> workspace tests **22/22**, public auth/agent smoke PASS (`corporate-agent=200`, `education-agent=200`,
> `runtime=shinrai-build-acp`, artifacts persisted), and public journey smoke PASS for Corporate Mail/Calendar/Meeting
> approvals, Education grade/exam approvals, and Factory launcher/browser-origin boundary. Authenticated in-app browser
> chat-surface visual proof remains gated by a signed-in controllable tab; the controllable fresh Factory tab correctly
> lands on `/factory/login` and shows `Shinrai Design`, `SHINRAI Factory`, and `Built by Shinrai`.

> 🟢 **2026-07-18 SHINRAI AGENT UI HARDENED TOWARD CODEX-GRADE PRESENTATION; FACTORY LIVE DEPLOYED.**
> Shinrai Design native agent responses now strip ACP/control labels (`available_commands_update`, completion/model events),
> ANSI/control noise, and raw tool-output diagnostics before they reach assistant prose. Tool-output failures are presented
> as a bounded Shinrai Build failure packet with failed tool, trace/error metadata, explicit no-write/no-approval/no-CAD-export
> authority status, and one safe retry action. Factory patch stack added `0024-factory-codex-grade-agent-ui.patch`; immutable
> runtime attestation now binds root `9cca5df5e66fbe505fa727c470caaa9ae480fce3`, patch stack
> `sha256:7602b8b404b3bffee825a3d0795d1e0a488c5cae469dcd7a642db4d6f0f1888a`, Grok Build source
> `8adf9013a0929e5c7f1d4e849492d2387837a28d`, and `shinrai-genius`
> `sha256:ed5614461538200943b0a5cf02e0890dcc22aea1de1eb3df1fe421d16ffd0a70`.
> Mac/GitHub commits: `SHINRAI-DESIGN` `7ae9cdc143128df18410f3f39b099992ba1c31c1`,
> `SHINRAI-FACTORY` `c717d1f58711f04aebb1172187e4841f5dbc9aec`, superproject
> `9cca5df5e66fbe505fa727c470caaa9ae480fce3`; WS was synced by bundles and the superproject was pushed to WS Forgejo.
> Verification: Mac and WS source checks passed (`native-workspace` 14/14, Factory deploy/attestation 29/29, shell/diff checks);
> live deploy passed Factory Python 205/205, image daemon 30/30, web 22/22, model registry all-contract PASS, healthy
> container restart, public `__candidate/health`, and login-page `Built by Shinrai`. Fresh browser tabs correctly require
> Factory login, so authenticated chat-surface visual acceptance still requires a signed-in tab reload. No legacy retirement,
> quarantine apply, or destructive deletion was run.

> 🟠 **2026-07-18 SHINRAI DESIGN PUBLIC CANDIDATE VERIFIED; LEGACY CORE SOAK STARTED, WIPE BLOCKED BY CODED GATES.**
> Public `shinrai.shristyverse.com` is served by the Shinrai Design candidate edge for Corporate, Education, and Factory.
> Browser and public smoke acceptance proved shared Shinrai UI/agent surfaces (`Built by Shinrai`, Shinrai Build,
> `shinrai-genius`, R-D-P-A-V-F), product isolation, Education communication-route 404s, Corporate approval-gated
> Mail/Calendar/Meeting journeys, Education grading/exam approval journeys, and Factory launcher/browser-origin routing.
> Candidate backup `20260718T100528Z-1523311` verified **18 volumes, 18 protected files, and 16 SQLite DBs**; scratch
> restore drill passed against that generation. Old Core containers `shinrai-core-fe`, `shinrai-core-be`, and
> `shinrai-gbrain` were stopped at **2026-07-18T10:10:04Z–10:10:16Z UTC** and public smokes still passed after shutdown.
> New retirement preflight `ops/ws-legacy-core-retirement-preflight.mjs` is committed and synced to Mac/GitHub/Forgejo/WS;
> WS tests pass and live evidence at `/home/dev/.shinrai/retirement-evidence/preflight-20260718T101907Z.json` reports
> deletion **blocked** until the 24-hour soak completes at **2026-07-19T10:10:04Z UTC** and 26 old Hermes/Core paths are
> quarantined under an explicit `/home/dev/.shinrai/legacy/...` boundary. Refined preflight evidence
> `/home/dev/.shinrai/retirement-evidence/preflight-refined-20260718T102428Z.json` keeps `product.env` and
> `product.env.bak` as retained shared operator-env paths rather than product-data deletion blockers. Do not delete old Corporate/Education/Core
> resources before signed retirement readiness verifies exact inventory hash and unchanged Factory guard resources.
> Follow-up guardrail `ops/ws-legacy-core-quarantine.mjs` is synced. WS dry-run plan
> `/home/dev/.shinrai/retirement-evidence/quarantine-plan-20260718T103145Z.json` is **blocked only by active soak**,
> plans 26 legacy path moves into `/home/dev/.shinrai/legacy/...`, retains 2 shared env paths, and flags 1 symlink-aware
> final-retirement move (`hermes-venv`). The apply command must not run before soak completion and a fresh public smoke.

> 🟢 **2026-07-17 MAC + WS PROJECT/STORAGE CONSOLIDATION COMPLETE; LIVE DATA UNMOVED.**
> The Mac now has one Shinrai workspace, `~/Desktop/SHINRAI-WS`; the five clean standalone Shinrai
> repository copies were preserved as ten verified legacy/candidate Git bundles under the ignored
> `salvage/mac-checkout-bundles-20260717/` root and then removed. The WS now has a machine-readable
> Shristyverse drive contract plus project registry, with one canonical source root at
> `/home/dev/projects`, product-separated Shinrai bulk roots on E:, operational roots on F:, and
> bounded build/download caches on D:. The active registry now contains only `shinrai`; unrelated
> training workspaces are outside the Shinrai development environment. Three clean, unmounted legacy Factory worktrees were preserved as verified
> bundles at `/mnt/e/shristyverse/projects/shinrai/shared/archive/ws-checkouts-20260717` and retired
> through `git worktree remove`; the live audit now passes checkout uniqueness and registry coverage.
> Ext4 remains at 83%. Docker still reports 658.3 GB of images and 585.2 GB of build cache; do not run
> a global prune until current/candidate/two rollback image digests are protected. The 277 GB D-drive
> dataset classification and every live database/model/container move remain separate checksum,
> backup, restore-drill, and public-health-gated work.

> 🟢 **2026-07-16 FACTORY INDEPENDENT PACKAGE DEPLOYED + HUMAN E2E VERIFIED; CANDIDATE SYNCED, NOT MAIN-MERGED.**
> `codex/factory-project-workflow-hardening` is aligned on the Mac, WS, GitHub, and Forgejo at
> `34fb3b4be1d4bbad8063b76e4a22a8b322d2ff82`. Factory is a complete standalone package: its own auth/session/signer,
> mail, corpus, GBrain/retrieval, private `shinrai-genius` path, and CadQuery executor. No Corporate/Education database,
> RAG, LLM, credential, or Docker network is in the Factory path. In the Codex in-app browser, a Factory corpus drawing
> completed evidence review → genius request → password re-confirmation → CadQuery 2.8.0 CAD (779 × 147 × 3 mm), and the
> persisted Gmail-document CAD verification record was rechecked (590 × 257 × 2.3 mm). Both artifacts are honestly
> `draft_non_manufacturing`; export remains blocked. `ripgrep` is now bundled and `OPENCODE_DISABLE_MODELS_FETCH=true`
> prevents runtime models.dev/GitHub startup egress. Source gates: Node 32/32, complete Factory Python deploy gate,
> ownership/layout, Bash, and diff checks pass. Do not merge this candidate to `main` without founder direction.

> 🟠 **2026-07-15 SHINRAI OWNERSHIP/CLEANUP CANDIDATE — SOURCE-VERIFIED, DEPLOY PENDING.**
> Corporate, Education, and Factory now expose the same canonical ownership facets under `products/`: FE, BE, AI,
> and Docs-Infra. Factory remains an unmodified pinned vendor submodule behind the SHINRAI edition adapter. Public
> contracts are named ShinraiDB, Shinrai Models, and ShinraiCode; vendor names remain only where provenance, package
> identity, build reproducibility, or licenses require them. Retired Qwopus/Qwen/North/coder launchers and alternate
> model-switch modes are removed; fast policy runtimes share `shinrai-genius`. Graphify completed a local AST-only
> audit of 786 SHINRAI-owned code files (19,673 nodes / 47,878 edges) and is not a product dependency. Gates: ownership
> and layout, auth boundary 28/28, operator auth 6/6, Factory Node 22/22, Bash/ShellCheck/Compose/diff pass. Factory
> Python broad run was 190/192 because one concurrent SQLite first-constructor test failed twice; the exact test passed
> in isolation, so database-bootstrap determinism remains open. No main merge. See `docs/CODEBASE-CLEANUP-LEDGER.md`.

> 🟢 **2026-07-14 FACTORY ACCEPTED MAINLINE ASSEMBLED; SOURCE-VERIFIED, DEPLOY GATE OPEN.**
> The clean Factory baseline and independently accepted mail-intake, relational catalog, immutable routing-evidence,
> and crash-atomic promotion slices are reconstructed in one linear candidate. Open Design remains an unmodified
> submodule pinned at `4567a0d57557b29eb79ef1f7a40826f2b801d982`; SHINRAI owns four reproducible edition patches.
> Local gates pass: Factory Python **72/72**, deploy/helper Node **13/13**, operator verifier **6/6**, focused Core auth,
> project layout, Bash syntax, patch reconstruction, and `git diff --check`. This is an intake-and-filing foundation,
> not a CAD release. The evidence-frontier fork was not merged because its accepted standalone schema conflicts with
> the accepted promotion fork; approval, release-hardening, and CI branches also remain unmerged after independent
> findings. Live Gmail/Graph, active GBrain indexing, page-ordered extraction, deterministic CAD, quotation, canonical
> WS deploy, restore, and browser acceptance remain gates. Authoritative scope and sequence:
> `docs/FACTORY-ROADMAP-2026-07-14.md`.

> 🟠 **2026-07-14 PR #25 INDEPENDENT AUTH-BOUNDARY FINDINGS CLOSED; SOURCE-VERIFIED, NOT DEPLOYED.**
> Runtime shutdown now accepts only `pgrep` status 1 as stopped; status 0 retries and every other status fails closed.
> Operator bootstrap owns a singleton active principal: first migration revokes all enabled pre-boundary accounts, normal
> password rotation preserves the principal, and an email handoff atomically revokes the old operator without allowing a
> retired account to be re-enabled. Token-file records bind principal ID, normalized operator email, tenant, and product;
> `/auth/session` accepts only a rich password token for the active operator, so product-scoped ops tokens cannot qualify.
> All four `RUNTIME_PORT_*` values are required from the protected literal `product.env`, validated and canonicalized once,
> then passed explicitly to both Hermes launchers and Core Compose; ambient assignments, missing/duplicate/invalid ports,
> and Compose defaults are rejected. Corporate/Education separation tests remain green. Final source gates: auth boundary
> **25/25**, operator verifier **6/6**, focused BE **267/267**, full BE units **1354 pass / 3 todo**, BE smokes **12/12**,
> BE type/build, Bash syntax, ShellCheck, Compose rendering, and `git diff --check`. Ingest/Brain/FE were untouched. PR #25
> remains draft; canonical WS migration, deploy, container inspection, and live browser proof remain a separate release
> gate. Do not deploy or merge.

> 🟠 **2026-07-13 CORE AUTH P1 FOLLOW-UP BUILT; SOURCE-VERIFIED, NOT DEPLOYED.**
> Core bootstrap custody now uses an operator-owned `0600` regular, non-symlink secret file. `product.env` and Compose
> carry only its path; only `core-be` receives a read-only mount. The deploy validates both files and trusted parent
> directories before sourcing, then launches Hermes runtimes through an explicit nonsecret `env -i` allowlist. Password
> sessions and switch tokens bind the current per-user `auth_version`; disabling the retired public identity or changing
> the operator password revokes prior tokens, while an unchanged restart preserves them. Public signup remains retired,
> EN/JA expose login only, and scoped sub-only ops tokens cannot represent password-auth sessions. Draft PR #25 remains
> blocked on the canonical WS deploy/migration/rotation replay, live container inspection, and browser proof; this lane
> must not deploy or merge.

> 🟠 **2026-07-13 FACTORY CLEAN BASELINE CANDIDATE — ISSUE #17, SOURCE-ONLY.**
> The Phase-1 Open Design reset is being reconstructed from exact `origin/main` `db268ec29320efb7ed2e71b2e8f8c2ba0393cea5`
> on `codex/factory-open-design-baseline-clean`. The blocked PR #4 head `aeafddfc6b9fa086b81b2380f35ca1a0038b0ba8`
> is reference material only; none of its commits are merged, rebased, or cherry-picked. This candidate contains the pinned
> Open Design engine, the Phase-1 edition patch, Factory retirement, and minimum redirect/deploy/backup/doctor hooks only.
> PR #5/#6 mail intake and routing are explicitly absent. The 2026-07-12 live evidence below remains historical evidence
> for the reference release and is not proof that this reconstruction SHA was deployed. The parent Guru/PM alone owns the
> Hubble architecture gate, integration, deployment, and merge. All older Factory pipeline blocks remain historical.
> **ISSUE #22 SECURITY CORRECTION:** this candidate exposes only Drawing review, Design workspace, and Engineering review.
> Every source-page review remains editable and non-manufacturing. The same-UID HMAC key, chat-confirmation parser,
> persisted confirmation record, 3D concept skill, and 3D UI entry are removed because the agent runtime could forge that
> proof and it did not bind complete source/evidence identity. Downstream concept activation and human-decision persistence
> stay blocked until an isolated human-approval signer satisfying issue #22 ships. The signed-confirmation and 3D statements
> in the 2026-07-12 block below are retained as historical evidence only and are superseded for this candidate.

> 🟢 **2026-07-12 FACTORY PHASE-1 RESET — OPEN DESIGN IS THE ONLY ACTIVE FACTORY APP.**
> Founder-directed clean restart: the prior Factory RFQ/email/file/CAD/mesh/quote/GBrain implementation, its Core
> routes and product namespace, its eval corpus, old runtime services, and duplicate pointer trees are retired. Factory
> now lives only at `projects/Factory`, an unmodified `nexu-io/open-design` git submodule pinned to
> `4567a0d57557b29eb79ef1f7a40826f2b801d982` (`0.14.2`, Apache-2.0). SHINRAI-owned integration is restricted to
> `deploy/factory-open-design/` and `ops/ws-factory-open-design-deploy.sh`: isolated data volume, local-model network,
> daemon token, Basic Auth edge, and `factory.shristyverse.com`. Corporate and Education remain in Core;
> `/factory` redirects to the standalone app. **All older Factory status blocks below are historical and superseded.**
> The replaceable edition layer now exposes four bounded workflows: drawing review, design workspace, 3D concept, and
> engineering review. Drawing review reads PDF/image pages in order, requires a complete evidence ledger + review JSON +
> editable HTML checkpoint, and binds direct operator confirmation to the review hash. Desktop and mobile expose a clean
> Agent/Preview workspace; English and Japanese are explicit single-language modes. 3D output is honestly `concept_only`;
> no STEP/DXF/manufacturing-CAD claim exists. Live PDF + PNG workflows, repair-after-failed-confirmation, signed approval,
> mobile preview, backup, isolation, and deployment health were verified on 2026-07-12. Future slices remain: email intake →
> deterministic client/project folders → GBrain evidence indexing → deterministic CAD → quotation rules.

> 🟢 **2026-07-10 FACTORY PRODUCTION HARDENING BUILT — deploy/corpus proof is the remaining gate.**
> Manufacturing readiness is now explicit (`draft` / `review_required` / `quote_ready`) and server-derived.
> `operator_confirmed` is audit intent only: it cannot soften topology, feature-count, bend, degraded-vision,
> multi-part, QA, or emit/artifact gates. Multi-part sheets expose per-part catalog/select/split; selected-part
> extraction scopes OCR and remains async/idempotent. Constraint geometry no longer fabricates hole midlines:
> hole count requires coordinate or pitch+offset/centerline evidence. Formed L/tray/hopper operations emit a shared
> deterministic model to CadQuery/STEP + OpenSCAD + DXF/unfold; compile records volume/bounds. Pipeline A runs once
> after complete document evidence, processes all selected pages, and retains page/view/bbox provenance. FE persists
> active jobs across refresh, distinguishes draft/review/quote-ready, clears blocked previews, hides manufacturing
> exports, and RFQ no longer treats `job_id` as CAD-valid. Release eval rejects false-ready/wrong-CAD and records SHA,
> model hashes, effective env, artifact state, bounds, and volume. Standalone Vite Factory FE removed.
> **LOCAL GATES:** kernel 107 · vision 24 · honesty 3 · FE unit/type/build · BE typecheck · API/compile/script smokes.
> **NEXT:** deploy same SHA to WS → 1-doc/tier API+browser → full 69-PDF zero-false-ready gate (easy 80% / standard
> 60% / complex 40%) → live `/factory/sketch` + RFQ proof → push GitHub+Forgejo and record measured baseline.

> 🟢 **2026-07-10 FACTORY SKETCH HARDENING — plate-extrude cube bug CLOSED + operator Generate/Confirm path fixed.**
> **Cube bug:** OCR `Height: 340` was misread as `t=340` → solid block on SPHC hoppers. Fix: `merge.harvest_sheet_thickness` / `sanitize_plate_extrude` prefer `SPHC 3.2t` gauges, reject outline dims; resolve + PATCH finalize clamp flat-plate extrude ≠ W/H. Live job `89e0e137…` re-finalized at **extrude=3.2mm** (STEP/STL regenerated). Formed hopper geometry still underfit (flat plate ≠ quote-ready).
> **Also this slice:** Spec↔Review sync · Generate no-op (stale verify_report) · L-profile bend repair · operator_confirmed soft gates · FE clarify/pipeline dock. Kernel tests green (`test_merge` + thickness cases).
> **NEXT:** formed/hopper multi-view IR (not flat plate); full `--limit 10` tier API + browser gates.

> 🟢 **2026-07-08 FACTORY PIPELINE v2 SHIPPED (Pipeline A strangler) — deterministic drawing parse → constraint graph → SketchIR → CadQuery/STEP; VLM fallback only.**
> **Decision:** evolve in-place (`projects/shinrai/factory/`), NOT full scrap. Default `FACTORY_PIPELINE_MODE=pipeline_a` (rollback `fugu_legacy`).
> **Spine:** `vision/dispatch.py` → `engineering_parser/` → `kernel/constraint_graph.py` + `ir_from_constraints.py` → `verify` + `qa_drawing.py` → emit; Qwen9B VLM only when confidence < `FACTORY_PIPELINE_A_MIN_CONF` (0.72).
> **P5.4 bend kernel:** SketchIR `sheet_bend` op + L-profile polygon IR; `verify.py` no longer blocks formed parts when bend ops present.
> **Timeouts:** `FACTORY_PIPELINE_TIMEOUT=1800` (BE + FE poll 1_800_000 ms). PixelRAG deferred until Pipeline A fails on ingest OCR; complex cap `FACTORY_PIXELRAG_COMPLEX_MAX_PAGES=12`.
> **STEP:** `emit_cadquery.py` AP242 with fail-soft fallback to default STEP export (compile sidecar validates header).
> **WS verified:** `ops/ws-factory-workflow-verify.sh` on `ja_plate_t10.png` → **`ready` in ~8min**, Pipeline A metadata (`confidence=0.83`, `pipeline_a_skipped_vlm`), STL 684B; tier eval `--limit 2` running (`/tmp/pipeline-v2-tier-eval.log`).
> **Baseline before v2 (browser 30-doc):** easy 3/10 ready · standard 0/10 · complex 0/10 (7 timeout @900s). **NEXT:** full `--limit 10` tier API + browser gates; tune eng-parser for standard tier lift.

> 🟢 **2026-07-02 (later) SINGLE-GENIUS RESTORED + FACTORY VISION CONSOLIDATED — the brain is repo-owned + restart-safe again, with real VRAM headroom.**
> The 26B-A4B QAT GGUFs were restored to `/mnt/d/models/gemma4-qat/` and the stack flipped back to the compose-managed
> single-genius doctrine: **`llm-genius` = 26B + mmproj on :8003** (image `llama-cpp-turboquant:cuda`, **turbo4 KV**, 256K×2
> kv-unified, ~145 tok/s — the MoE ~4B-active is FAST) + **`llm-qwopus` fast-lane on :8004** (Conductor Worker rides it,
> unchanged code), both `restart: unless-stopped`. **`ops/ws-llm-switch.sh product` is VALID again** (it always encoded this
> exact topology); the interim sibling-served 12B+E4B stack is gone. `.env` phase-2 config documented in
> `deploy/llm-stack/.env.example`. **FACTORY vision consolidated onto the genius** (A/B on real sketches: 26B found
> plate+holes, was faster, and parsed the JA φ-disk the 12B broke on) → the manual 12B server on :8005 RETIRED
> (`ops/ws-factory-vision-12b.sh` = escape hatch only; compose default now `:8003`/`shinrai-genius`). That freed ~8GB:
> **GPU now ~39.7/49GB (~9.4GB headroom)** with everything live (genius, qwopus, embed, rerank, Unlimited-OCR).
> `extract_sketch._normalize_vision_ir` hardened: rect `points`→corner/w/h coercion, geometry backfill from the model's own
> dimensions[], position-unlabeled holes placed on the plate midline + `hole_position` clarify (operator round-trip →
> ready SCAD + rendered holes — verified live e2e), duplicate circle-outline drop. Git reconciled: the WS's 5 FACTORY M1
> commits were already in Mac history (no divergence — WS was just behind); WS fast-forwarded to main.
> 🔑 **THE REAL MEMORY ROOT CAUSE FOUND + FIXED (VENDOR.md #11e):** hermes `POST /v1/runs` PERSISTED every turn to
> SessionDB but NEVER REPLAYED it — every turn ran `history=0` (agent.log proof), so in-chat memory was broken at the
> runtime layer regardless of the earlier BE single-runtime fix (necessary but not sufficient; the model denied knowing
> or CONFABULATED, e.g. invented "KITSUNE-7" for a codename it was told was HOSHIZORA). Fix: `_handle_runs` now hydrates
> `conversation_history` from SessionDB for existing caller-supplied session ids — the exact loader `/v1/chat/completions`
> always used. Explicit history/previous_response_id still win; flush `start_idx` guarantees no re-persist duplication.
> VERIFIED live: corporate + factory follow-up turns answer from history (`history=2` in agent.log). The BE-side rolling
> summary (every 6 turns) is now the compression layer on top, not the sole memory.

> 🟢 **2026-07-02 CONDUCTOR (Fugu-Ultra-style role orchestration) LIVE for all 3 products + OCR container decoupled.**
> **Conductor** (`BE/src/lib/conductor.ts`, wired in `routes/chats.ts`): the **E4B Worker** (fast lane :8004) plans every
> turn in one cheap JSON call — `{web, ground, complexity}` — replacing the brittle keyword regexes with a real classifier;
> the **26B/12B Thinker** (the hermes agentic runtime) is UNCHANGED and still owns tools + the moat mint + the streamed
> answer (the plan only shapes its web-gate + grounding inputs, never its authority). **Verifier** role is reserved for the
> next eval-gated slice (a grounded-faithfulness trust signal, NOT a blocking rewrite — post-answer reflexion measured
> net-negative here). FAIL-SOFT: any error/timeout/non-JSON → the deterministic regex heuristics; `SHINRAI_CONDUCTOR=0`
> forces pure-heuristic. Signals are UNION-biased (classifier OR heuristic says web/ground → honour it) so the founder's
> "always/auto web" intent holds even if the tiny router is unsure. **Eval gate PASSED** (`BE/tests/conductor.eval.mjs`,
> 16 labeled turns vs live E4B): web 14/16 (heuristic 13/16 — Conductor ≥ heuristic), ground 16/16. **Live-verified all 3
> products:** memory continuity (corporate recalled a fact across turns), auto-web (factory "latest LME price", globe OFF →
> `web_research` fired), Conductor plans logged `source=conductor`, moat intact (email tool → `approval_draft` in the pending
> queue, nothing sent), Edu⟂Corp/Factory separation intact (corporate token + factory header → 403). Commit: bfa2e90.
> **⚠ SUPERSEDED (2026-07-02 later):** the paragraph below was written when compose genius died briefly; **26B + qwopus is restored** via `ops/ws-llm-switch.sh product` (see block above). Ignore the 12B sibling-stack note.
> ~~The intended live brain is now the **12B (:8003 sarkaar-genius) + E4B (:8004 sarkaar-basic)** stack~~ … `llm-genius`/`llm-qwopus` compose containers are the stale 26B path — leave stopped.

> 🟢 **2026-07-02 UNLIMITED-OCR = THE DOC-PROCESSING LANE FOR ALL 3 PRODUCTS (founder directive, LIVE).**
> **CUTOVER (2026-07-02):** SHINRAI now runs its OWN `unlimited-ocr` container (repo: `projects/shinrai/ingest/unlimited-ocr/`,
> in `deploy/product/docker-compose.yml`, host :9011, reached by core-be as `http://shinrai-unlimited-ocr:9010`), decoupled
> from the SHARED :9010 MCP that Hamro Sarkaar also uses (do NOT seize :9010). The container cleans the model's
> `<|ref|>/<|det|>` grounding tags → plain `<PAGE>` Markdown. `SHINRAI_UNLIMITED_OCR_URL=http://shinrai-unlimited-ocr:9010`
> in `~/.shinrai/product.env`. All 3 products verified through it.
> **baidu/Unlimited-OCR** (3B MoE R-SWA long-doc parser, MIT, OmniDocBench 93.9, beats DeepSeek-OCR) is now the on-prem
> doc→Markdown MCP feeding corporate + education + factory. The plumbing already existed (`routes/ingest.ts`
> `unlimitedOcrChunks` → `SHINRAI_UNLIMITED_OCR_URL/v1/parse` → sidecar `/chunk-markdown`); it was just OFF. Wired
> `SHINRAI_UNLIMITED_OCR_URL=http://host.docker.internal:9010` in `deploy/product/docker-compose.yml` + core-be. Because
> core-be owns `/agent/ingest` for EVERY product, one env flip upgraded all three at once; each still indexes into its OWN
> per-(tenant,product) GBrain (separation unchanged). **Proven live:** a doc ingested for all 3 → core-be logs
> `[ingest] unlimited-ocr lane: N chunks` ×3. **FAIL-SOFT:** unset/unreachable MCP → BE silently falls back to the
> deterministic LiteParse/ODL/PaddleOCR-jpn chunks, so a down MCP never breaks ingest. **Weights:** `/mnt/d/models/unlimited-ocr`
> (6.4GB, HF snapshot). **Serving:** the live :9010 is a manual venv process in the sibling `shristyverse-train`
> (`shared.mcp.doc_processing_server`, backend=local, GPU). **Hardened replacement committed:** `projects/shinrai/ingest/
> unlimited-ocr/` (Dockerfile + FastAPI `/v1/parse` wrapping `model.infer_multi` → `<PAGE>` markdown; CUDA 12.9 base;
> eager/SDPA attn — no flash-attn, runs on the Ada sm_89 card). Cutover of :9010 to the container = low-risk follow-up (do
> in a window; don't kill the sibling process blind). **FACTORY sketch** = Pipeline A default + Qwen9B VLM fallback on `:8009`; Unlimited-OCR owns generic doc parsing. mmproj on the E4B (:8004) present but unused for docs.

> 🟢 **2026-07-02 PA-GRADE FIXES LIVE + BRAIN-TOPOLOGY MEASURED (founder session).** Two ship-and-verified fixes (commit
> `de93524`): **(1) conversation memory no longer fractures** — chat turns previously rerouted to the fast-lane runtime
> (:8803/8804) when web toggled ON, and that runtime keeps its OWN hermes SessionDB → toggling web mid-thread split the
> conversation across two brains ("i enabled the web" → model forgot everything). `runChatTurn` now ALWAYS uses the single
> per-product genius runtime (fast lane stays for BE utility calls only). Proven live: state-fact-web-off → recall-web-on = OK.
> **(2) web is always/auto** — composer globe defaults ON (opt-out); BE `detectWebIntent()` auto-enables web on any query
> needing current/external info (latest/today/price/news/stock/weather +JA), so no more "turn on the globe and resend"
> dead-end. Proven: "latest Nepal stock prices today" with globe OFF auto-fired web_research. Only the QUERY hits the web;
> tenant data never leaves; fetched content stays UNTRUSTED.
> **PER-USER KG-RAG INDEPENDENCE CONFIRMED (already built):** each product has its own DB plane + own GBrain (`gbrain` vs
> `gbrain-factory`) + per-(tenant,product) semantic/episodic/workspace memory. The 3 products are genuinely separate +
> separately sellable today.
> **"FUGU ULTRA" (Sakana) = learned Thinker/Worker/Verifier orchestration over a MODEL POOL (TRINITY+Conductor papers), NOT
> speculative decoding.** Founder directed an e4B+12B Fugu-style orchestration for all 3 products. **MEASURED on the WS
> (side port :8006, product untouched, torn down after):** llama.cpp spec-decode **does NOT engage** for the Gemma-4 QAT
> GGUFs — both `-md E4B` and the 12B MTP head log `no implementations specified for speculative decoding` (MTP head also
> `failed to create llama_context`). Dense 12B ≈37–41 tok/s, reasons-first (needs `--reasoning-format deepseek` or emits
> EMPTY content — same qwopus/coder bug); JA keigo strong. The live genius is the **26B-A4B MoE (~4B active) + mmproj** —
> FASTER than the dense 12B AND multimodal. **DECISION (founder): do NOT swap the brain** (12B = slower + text-only + no
> working spec-decode = regression). **KEEP 26B as the brain; build the Fugu Conductor AROUND it** — Thinker=26B (unchanged),
> Worker=E4B (:8004-class: intent/route/draft/readouts), Verifier=E4B (selective, grounded turns only). ⚠ On OUR stack a
> naive post-answer reflexion verifier was already measured net-negative (llmSelfCorrect removed 2026-07-02) — the Conductor
> Verifier MUST be eval-gated (P5/P6 corpus) to beat that bar before going live. Conductor = next build session.
> **Also this session (commit `2a6242d`):** route-by-route BE security audit + fixes — CRITICAL factory job IDOR closed
> (sidecar tenant-scoped; owner 200 / foreign 404 proven), IMAP-connect SSRF guard, blob tenant/product path validation,
> file_id validation, /auth rate-limit; dead code purged (stale `projects/dimdraft/`, unused symbols, orphan UI wrappers);
> FACTORY got its own hermes runtime (:8805) + gbrain-factory so its Assistant works. Runtime-key desync (live 502s on all
> agent turns) fixed via `ops/ws-runtime-resync.sh` (now also mints/starts the factory runtime).

> 🟢 **2026-06-17 HYBRID MEETINGS STACK (founder directive) — CPU ASR + Gemma 4 genius minutes (+ audio-in path queued).**
> **Gemma 4 is audio-in natively** (same mmproj family as vision) — hybrid doctrine locked:
> **Layer 1 (verbatim backbone, CPU):** kotoba-whisper (JA) + faster-whisper-large-v3-turbo + sherpa-onnx
> pyannote-seg diarization (`asr:8211`) → diarized `transcript` segments with speaker labels. Stays on CPU
> to avoid GPU contention with the 26B genius.
> **Layer 2 (structured minutes, GPU genius):** `BE/src/lib/meetingMinutes.ts` + `MEETING_MINUTES_SIG` —
> Gemma 4 26B synthesises Granola/Otter-style minutes (Summary · Decisions · Action Items table · Open
> Questions · Notes; `[TBD]` anti-hallucination; ~600w cap) from the diarized transcript via `POST
> /agent/meetings/:id/minutes/generate`. FE shows preview then moat-commits via `meeting_minutes_writeback`.
> **Layer 3 (queued, eval-gated):** when llama-server exposes Gemma 4 audio-in on the genius stack, optional
> `SHINRAI_MEETINGS_GENIUS_AUDIO=1` — pass the recording alongside the transcript for name/decision
> disambiguation and JA proper-noun polish. Do NOT replace Layer 1 verbatim ASR; augment only. Qwopus stays
> OFF this path (minutes = correctness-critical JA keigo → genius only). **Playback:** originals persisted
> to blobStore; `GET /agent/files/:id/audio` ffmpeg-transcodes exotic containers (incl. Apple **.qta** iPhone
> 16 Pro voice memos → MP3) for HTML5 `<audio controls>`; ASR extracts QTA AAC fallback track pre-whisper.

> 🟢 **2026-06-16 P10·A UI ELEVATION (Slices 1–8) + P10·F1 BACKUP — Mac=GitHub=Forgejo @ `edcba34`; WS product @ `14df062`(FE)+`30eb181`(F1).**
> Dual-agent mode (founder directive): **Cursor=FE implementation, Claude=BE+chrome-verify+plan; founder relays Cursor output.** Per slice:
> static-review diff → deploy-as-patch to WS (ssh STDIN for >600-line diffs) → **chrome-verify LIVE on shinrai.shristyverse.com** → commit
> → push both → ff-merge WS git. **Slices 1–8 shipped+verified:** Assistant (conversation·"Thought for Ns"·composer·hero) · Email (kbd/search/
> triage, STATIC — no mailbox) · **Approvals+4.5 (real 信 hanko seal · consequence clarity · 422-error mapping)** · **Grading (full moat loop
> e2e: draft→seal→committed record)** · **Brain (search · bbox-TRUST rectangle on source)** · Files (upload→ingest·per-format viewer·
> delete-confirm) · Exams (structure). **BE moat-UX fix `c5897dc`:** approve precondition (no mailbox) → **422+reason+release-to-pending**, NOT a
> Cloudflare-masked 502 (live-caught during S4 verify). **P10·F1 `30eb181` (CRITICAL, restore-verified e2e):** `ops/ws-sqlite-consistent-backup.sh`
> — online `.backup` of all 20 live DBs (Core-BE+18 GBrain+Forgejo)→integrity-staging→restic, wired into campus-backup (daily 03:30); closed WAL
> crash-consistency AND the product-DBs-were-in-no-backup gap (restore core-be → integrity=ok, chat_turns=77). **Both moats — hanko seal +
> bbox citation — PROVEN LIVE.** OPEN (founder): Mutant D/D' web-lane doctrine (recommend sanction-as-exception) · Email/Calendar mailbox cred
> (set in WS `~/.shinrai/product.env`) · next = F1b Litestream / F2 fs-immutability+restore-drills / cross-page shell polish. Details: STATUS.md +
> memory `state-2026-06-16` + `moat-approve-error-semantics-2026-06-16`.

> ❌ **2026-06-15 P10·C1 DEPLOYED + MEASURED → NO RECALL LIFT; DEFAULT OFF.** WS synced `78e5ceb→44348f9`
> (Forgejo-pull hangs → thin git bundle ff-merge), core-be rebuilt via compose (fastlane env preserved),
> C1 multi-query+RRF measured on JDocQA (`evals/c1_recall_eval.py`): baseline hit@1 0.70/@4 0.70/@8 0.75 vs
> multi-query 0.65/0.667/0.733 — **regressed** (Δ −0.05/−0.033/−0.017; ≈neutral even with original×3 weighted
> RRF) for **~8× latency** (169s vs 22s/60q). Root cause: monolingual-JA + strong bge-reranker → equal-weight RRF
> discards rerank order, variants dilute the good original signal, cross-lingual variant = noise. **Flipped
> `MULTIQUERY_ON` to opt-in (`SHINRAI_MULTIQUERY=1`); code kept fail-soft.** Revisit only on a genuinely
> cross-lingual / lexical-gap corpus + with variant-tail-only augmentation (recall-only, can't regress hit@1).
> Recorded: testdata/evals/README.md. **NEXT = P10·F1 crash-consistent SQLite backup (CRITICAL).**

> 🟢 **2026-06-11 P6/P7 LIVE on public domains.** `shinrai.shristyverse.com` + `shinrai-api.shristyverse.com`
> serve 200 via containerized cloudflared on `shinrai-net`. CF dashboard Public Hostnames fixed
> (`core-fe:3137` / `core-be:3001`); **ingress-shim removed.** ⏳ Rotate tunnel token (transited chat).
> Secrets: `/home/dev/.shinrai/product.env` + `cloudflared-credentials.json` (never in git).
> BE `CORS_ORIGIN=https://shinrai.shristyverse.com`. WS canonical checkout: `/home/dev/projects/shinrai-ws`.

> 💥 **2026-06-10 THE WIPE.** A rogue AI agent deleted: the Mac workspace (`~/Desktop/SHRISYVERSE-WS`,
> incl. the SHINRAI-Core git repo + the frozen oracle clone), the WS source trees (`/mnt/e/mac-share/projects/*`),
> ALL docker images+volumes (live product, genius, supabase, tenant data), ALL models
> (`/mnt/d/models` — gemma4-qat 31G + retrieval), and every recent backup (`/mnt/d/backups`,
> `/mnt/e/ai/backups` incl. same-day `core-data-pre-reseed`). The live domain is DOWN.
>
> 🔐 **OFF-SITE BACKUP (founder 2026-06-10): pushed to GitHub `jaishy0x/SHINRAI` (private) + on-prem Forgejo.**
> `git push origin main` now pushes to BOTH (origin has dual pushurls). gh account = **jaishy0x** (NOT 0xjaishy —
> different account; token in the Mac keychain, `gh auth switch --user jaishy0x`). Salvage tars were PURGED from
> git history (they held the restic+forgejo passwords) — `salvage/` is gitignored, lives on disk + WS restic only.
>
> 🧠 **SINGLE-GENIUS DOCTRINE (founder 2026-06-10): ONE model does everything, squeezed to MAX.** Dropped the 12B
> tier. The **Gemma 4 26B-A4B QAT (MoE ~4B active) + its mmproj** is the SOLE brain: text + tools + vision/doc-
> understanding + voice-understanding. Config (deploy/llm-stack): `-c 524288 -np 2 --kv-unified --reasoning-budget -1`
> → FULL 256K context per conversation (n_ctx_train=262144), 2 concurrent, UNLIMITED thinking. **Measured full
> stack 26.3/48GB (22GB headroom); TEXT+VISION verified live.** ASR→CPU. TRUST LAW: the VLM NEVER draws bboxes
> (deterministic extractors own coordinates; the 26B reads/verifies — G0-proven). Design supplement updated:
> docs/DESIGN-V2-SYNTHESIS.md + docs/EMAIL-CALENDAR-PLAN.md (odysseus IMAP/CalDAV lift, all writes moat-gated).
>
> ✅ **REBIRTH MILESTONES (2026-06-10, same day):** WS beast REBUILT FROM ZERO as code
> (`ops/ws-bootstrap.sh`, campus-doctor 8/8: docker+GPU-in-container, Forgejo :3000 loopback,
> dual restic E:+F: with real snapshots, networks, drives). Workspace home = `~/Desktop/SHINRAI-WS`
> (founder-chosen), **pushed to Forgejo `shristyverse-ops/shinrai-ws`** (tunnel: `ops/forge-tunnel.sh`;
> creds: Mac ~/.git-credentials + WS /mnt/d/secrets/). Design of record: `docs/PRODUCT-DESIGN.md`.
> NEXT: re-clone hermes-agent+odysseus refs → P2 models (gemma4 QAT, bge-m3, reranker, ASR) → P3 moat
> rebuild-from-spec → P4 persona-mesh build.
>
> **SALVAGED (verified 2026-06-10):**
> - ✅ restic snapshot `a52cfe60` (2026-05-19, repo `/mnt/e/shristyverse/backup-repo`,
>   password `/home/dev/.config/restic/password`) — frozen **Shinrai Production v0.1.0** (THE MOAT,
>   genius, mcps), factory, llm-stack, ops, docs → restoring to WS `/mnt/d/restore-20260519/`.
> - ✅ `/mnt/e/mac-share/factory/train-model/` — the live factory tree (untouched).
> - ✅ Codex's final 28-file FE/BE harvest → Mac `salvage/codex-ws-harvest-28files-20260610.tgz`
>   (files-DELETE route, deleteFile/deleteDoc store methods, oauth typo fix, moat save-generator
>   byte-parity test 6/6, FE polish + i18n).
> - ✅ This agent's context+memory: the COMPLETE old AGENTS.md, all gotchas/decisions, and the full
>   G1–G3 doc-ingest code (tables[], ODL adapter, PaddleOCR adapter + density gate + tests) — regenerable.
> - ✅ ollama + `gemma-code`; `/mnt/d/docs/WS-LAYOUT.md`; ops scripts (campus-backup/doctor, bootstrap-restic).
> - 🔒 TWO LOCKED restic repos with many snapshots (`/mnt/f/restic-snapshots`, `/mnt/e/archive/restic`)
>   — **FOUNDER: find these passwords** (password manager?); they may hold newer source.
> - ❌ Lost for good (unless the locked repos open): SHINRAI-Core git history (commits `38f4364`→`6ea3c30`),
>   live tenant/demo data, the QAT models (re-downloadable), cutover overrides + BRING-UP.sh.
>
> **NOW EXECUTING: `ROADMAP.md` — the from-zero rebuild.** P0 salvage → P1 survivability
> (Forgejo remote + 3-2-1 restic + blast-radius rules) → P2 WS infra → P3 moat resurrection →
> P4 core re-architecture → P5 doc-ingest/retrieval → P6 real datasets → P7 deploy+verify → P8 hardening.
> Architecture + drive doctrine: `docs/ARCHITECTURE.md`. Mac root: `~/Desktop/SHINRAI-WS/` (founder-chosen, 2026-06-10).

> 🟢 **2026-06-10 P4·5 MOAT-IN-LOOP SHIPPED + LIVE-VERIFIED (resume here → next = the KAIZEN loop).**
> Built exactly to `docs/MOAT-IN-LOOP-PLAN.md`, all 10 steps: `agents/shinrai/moat_signer.py` (path-bound
> shim to the byte-intact moat) · MOAT_SECRET plumbing (mk-home 6th arg; BE `src/lib/moat.ts` computed-
> specifier import + boot self-test; doctor containment check) · **10 mint-only tools 1:1 with the frozen
> union** (`agents/shinrai/tools/`, `_mint.py` core: tenant from the run session contextvar (BE-bound
> `user_id`, key-gated, never model input), product from home env, mint-then-self-verify, fail-closed on
> missing secret/tenant/product) · shinrai_* toolsets product-gated in the home config (corp: inbox/calendar/
> meetings/files/brain; edu: files/brain/grading/exams) · 3 ADDITIVE vendored hooks (toolsets merge, discovery
> import, advisory mutating union — VENDOR.md #10/#11; absent overlay → vanilla, fail-closed) · api_server
> pushes ONE additive `tool.result` frame for allowlisted mint results · agentRuntime validates fail-closed →
> persists token BYTE-INTACT into the ns-gated approvals table → emits `approval_draft` · landing SOLELY via
> `POST /agent/approve`: one-shot CAS → verify (NEVER re-sign) → tenant/product cross-check → sole executor
> dispatch (`src/lib/actionExecutors.ts`; real executors land P4·6+, no executor → 501 + claim released).
> **Gates: moat-loop.smoke 13/13 (mutants A–G + concurrency race; CAS-drop + neutered-signer drills RED-
> verified) · byte-parity 20/20 · save-gen 6/6 · turn/store/separation green · tsc clean.**
> **LIVE vs the real 26B (tunnel): JA email mint→approve→landed EXACTLY once→replay 409; EN calendar mint;
> foreign tenant/product walled (409/empty list); reject = no side effect; BE log clean.** Live finding fixed:
> the model CLAIMED a draft without calling the tool → persona now carries the approve-then-send tool doctrine
> (never claim a draft without a draft_id) + write toolsets; re-verified one-shot EN mint. Recipe in STATUS.md.
>
> 🟢 **2026-06-10 P4·7–P4·10 BUILD LADDER COMPLETE (resume here → next = P5 real datasets).**
> **P4·7 GBrain ✅** degraded-mode RAG (Sudachi FTS5 + dense/BM25 RRF → rerank; ns SQLite; BE groundInBrain→agent_sources; brain pytest 54/54).
> **P4·8 FE shell ✅** Next.js :3137, brand tokens, EN/JA i18n, Assistant SSE + trace + approvals + sources panel.
> **P4·9 TRUST ✅** citationLadder [n] verifier → citation_verification frames; FE bbox overlay + clickable refs.
> **P4·10 persona mesh ✅** orchestrator/inbox/calendar/grading/exams personas; FE handover/plan frames; Education skeleton pages.
> Kaizen persona fix merged. P4·6 recall gate: proceed with measured baseline (founder decision locked in STATUS).
>
> 🟢 **2026-06-10 P4·6 INGEST SIDECAR BUILT + ADVERSARY-HARDENED (historical — see above for current next step).**
> Built to `docs/INGEST-PLAN.md` (11 steps) in `projects/shinrai/ingest/` (uv pkg `shinrai_ingest`).
> **Hybrid engine:** LiteParse 2.0.7 text+bbox+page-segment spine (real engine, Mac-runnable) · ODL
> 2.4.7 tables lane (hardened DIRECT-child JVM spawn — the wheel's `run_jar` is timeoutless — +
> `-Xmx`/concurrency-sem; the ONE bottom-left→top-left flip lives in `coords.py`; fail-soft `[]`;
> `layout_mode` default off) · PaddleOCR-jpn 2.10 behind LiteParse's `ocr_server_url` (separate
> OCR_API_SPEC image, `det_limit_side_len=2880`, polygon-forwarding, thread-locked, **language
> allowlist = zero runtime egress**) · chunker **lifted verbatim** from internal-rag @8b90cc7
> (char-span + page-span tracking — the citation primitive). `POST /ingest` additive contract
> `{source_kind, chunks[], tables[], regions[], assets[]}`; the sidecar **NEVER embeds / writes-brain /
> egresses** (Node owns those); ns fail-closed defense-in-depth. `coords.py` = THE single conversion
> module, every parser ships a render-verified golden bbox overlay. **THE HIGH pixel-cap finding
> CLOSED** (per-page budget now WIRED into the live parse path + PIL ceiling).
> **Gates: Mac `uv run pytest` 99/99 · mutants A–H RED-verified · adversarial-verify (workflow
> w40nil470) 20 findings, ALL survived refutation → distinct defects FIXED** (zip-bomb prefix
> fail-open, dead pixel-budget, NUL→cells, OCR engine thread-safety, OCR-egress language allowlist,
> ODL heap/concurrency caps, tenant control-char log-injection, ghostscript no-op, license-manifest
> vs the real JAR incl. JJ2000-use-restricted) — ledger `agents/ADVERSARIAL-VERIFY-P4S6.md`.
> **AGPL gate (resolved clean):** the gs build-assertion fired, but it was a FALSE POSITIVE — the regex
> `libgs` matched the base image's `libgssapi-krb5` (Kerberos, MIT). Verified real `ghostscript`/`libgs10`
> are a *Recommends* excluded by `--no-install-recommends` (NOT installed even with LO+IM). So the
> office/image funnel STAYS, the image IS AGPL-clean, and the assertion now matches package identity
> (`ghostscript|libgs[0-9]+|libgs-common`). Lesson: a too-broad license grep is itself a defect.
> **⚠️ RECALL = FOUNDER-GATED (the INGEST-PLAN step-10 OPEN item, NOT a code bug):** WS real-engine JA
> char-bigram recall on SYNTHETIC rasterized-born-digital fixtures = **s104 0.858 · 085 0.724 · ja 0.761**
> (dpi 150→300 was a real fix, lifted s104 from 0.293). The 0.907 threshold came from a DIFFERENT
> pre-wipe corpus; **G0's own best was 0.883 (< 0.907)** so it was never met even there. Per the plan:
> do NOT improvise a second text lane — threshold-recalibration / spine-fallback is a founder decision,
> and genuine-scanned validation deepens at P5/P6 with real datasets. Numbers in `ingest/eval/`.
> **NEXT = P4·7 GBrain** (degraded-mode RAG first; consumes the `/ingest` contract).

> **P4·5b KAIZEN ✅ SHIPPED + LIVE-VERIFIED (same day, founder pulled forward):** `agents/kaizen/kaizen.py`
> — offline PROPOSE-ONLY improvement loop (reads logs → 26B proposes → `kaizen/<ts>` branch via detached
> worktree, main untouched, human merges = the approval). Allow-list 6/6 verified (moat/BE/hermes/traversal
> refused). First live run detected the real claim-without-mint incident from logs and proposed the persona
> fix → **branch `kaizen/20260610-051359` MERGED ✅** (STATUS P4·5b). Rejected SIA levers: weights +
> scaffolding self-rewrite (the wipe's failure mode). 🔑 GOTCHA: open-ended review asks → the 26B deliberates
> forever; `response_format:{"type":"json_object"}` makes it answer (use for EVERY structured synth call);
> distill SSE before feeding. ✅ MOAT_SECRET gate RESOLVED at P6: 64-char auto-provisioned in WS
> `~/.shinrai/product.env` (never in git; PM auto-provision authority per Learned Preferences).

---

## 0.5 THE COMPANY (read this as identity)
**Shristyverse G.K / スリスティバース合同会社** — an AI startup in Japan. Every product is
**bilingual JA+EN by construction** (never an afterthought). Every product **deploys on-prem at
client sites** — infra, AI models, RAG, the Brain: ALL local, zero cloud on client data; develop
with the client-on-prem deployment in mind at every step. And everything we build must be
**latest + SOTA** in technique and technology — we do not ship yesterday's stack.
The Mac workspace (`~/Desktop/SHINRAI-WS`) and the WS drives serve MULTIPLE company projects:
today `projects/shinrai` (corporate + education); future products land as siblings.

## 1. THE PROJECT
**SHINRAI (信頼)** — bilingual (EN/JA) **on-prem agentic AI workspace for Japanese enterprises**.
Two products on shared infra: **Corporate** (email · calendar · meetings · files · approvals · knowledge)
and **Education** (grading · exams · files). The moat = the **HMAC approve-then-send HITL gate** +
**Edu⟂Corp data separation**. Live domain: `shinrai.shristyverse.com` (LIVE since 2026-06-11).
The product LLM is ONE on-prem model: **Gemma 4 26B-A4B QAT + mmproj** (text+vision+voice-understanding);
bge-m3 embed, bge-reranker-v2-m3, faster-whisper ASR (CPU utility). **NO TIERS** (DECISIONS-2026-06-10 #6).

## 2. SACRED INVARIANTS (never violate)
1. **HMAC byte-parity** — Python==Node canonicalJson+sign+verify byte-identical (20/20 + save-gen 6/6).
2. **The 10-member frozen `ApprovalActionKind` union never widens.**
3. **Edu⟂Corp separation** — bidirectional zero-leak at every layer; `product` from header/context, never a body.
4. **On-prem** — no cloud LLM/ASR/embed/OCR on tenant/student/corp data. Ever.
5. **Fail-closed** — auth/approval/separation gates BLOCK on error.
6. **The frozen oracle is read-only** — never mutate its SOURCE (runtime env/config OK).
7. **Brand engraving** — every shipped model artifact carries SHRISTYVERSE G.K (JAPAN) + スリスティバース合同会社.
8. **Verify-state before asserting** — check the live system before baking IPs/paths/ports/ids anywhere.
9. **EN+JA bilingual, zero leakage** (language policy in §3).
10. 🆕 **SURVIVABILITY** — every repo has the Forgejo remote; commit+push at every green step; restic
    snapshot before ANY destructive op; archives MOVE to `/mnt/e/archive/`, never delete; restore drills monthly.

## 3. HOW I WORK (durable rules)
- **Chrome-devtools full-stack verify** before declaring product work done: real rendered behavior,
  EN⟂JA, separation, moat surfaces, console clean. Never off the diff alone.
- **Full autonomy** (founder mandate 2026-06-10): never ask between steps; plan as PM; execute via /loop
  until verified. Surface only founder-only creds/decisions + broad-blast-radius destructive ops.
- **Verify by runtime effect; trust-but-verify; re-run real gates.** Mutation-prove security/separation tests.
- **NO TIERS** — one model, one endpoint; orchestrator = a role, not a model (DECISIONS #6). **Agentic, not toggles.** **UI cleanliness** (one affordance).
- **Language policy:** chat mirrors the user's message language; artifacts follow recipient/source language;
  UI chrome follows locale; user content never auto-translated; identifiers stay canonical.
- `Cache-Control: no-store` on tenant-private reads; new HTTP verbs need CORS allow-list updates.
- Restart daemons before smoke after BE changes; `run_in_background` for anything outliving a turn.
- **Test fixtures travel by file path (curl -F), never hand-transcribed base64** (same-length corruption bit us).
- **Before any ws-sync/deploy: check for divergence** (the WS may carry uncommitted work from parallel agents — md5-manifest diff, harvest first). Prefer git push/pull via Forgejo over tar sync.

## 4. KEY DECISIONS (carried from the old brain)
- **ADR-0001 strangler clean-core**: carry the moat byte-intact; redesign accreted layers. The frozen tree = parity oracle.
- **ADR-0002 durable workflows** (DAG IR, nonce idempotency) · **ADR-0003 brain graph-RAG** (bge-m3 + ns-gated VDB,
  groundInBrain pre-step, honest-503) · **ADR-0004 vertical packs** (action_kinds ⊆ frozen union) ·
  **ADR-0005 genius-proxy** (Core proxies the genius; tokens pass byte-intact, no re-sign) — P4 evolves this
  behind a clean orchestrator interface (a seam only — NO second model behind it, DECISIONS #6).
- **Model doctrine:** official high-level models only (no custom finetunes for now); swap-by-env;
  engrave-by-metadata pre-GA (founder-gated). ONE model, NO TIERS (DECISIONS #6).
- **Extend UI (extend-hq/ui) — evaluated 2026-06-11, ADOPT SELECTIVELY post-GA (FE polish track).**
  MIT, shadcn-registry copy-in (source lands in OUR tree — doctrine-perfect: customizable, no vendor
  runtime, no API key documented). 502★, prod-tested by Extend. Adopt: `pdf-viewer` +
  `bounding-box-citations` (upgrade the hand-rolled P4·9 TRUST overlay), `docx/xlsx/csv viewers`
  (real gap — sources panel can't preview office docs we ingest), `file-upload`/`thumbnail`
  (composer). SKIP: e-signature (approvals are HMAC moat, not e-sign). Adoption gates: per-component
  transitive-license check (the AGPL lesson — verify what the viewers wrap), chrome-devtools
  zero-egress check (invariant #4), JA fixture render check (CJK undocumented). github.com/extend-hq/ui
- **Knowhere (Ontos-AI) — evaluated 2026-06-11, NOT adopted; pattern-steal the hierarchy idea (eval-gated).**
  Founder raised the doc-memory layer github.com/Ontos-AI/knowhere (Apache-2.0, 1.2k stars, open-sourced
  2026-05-07). Verified blockers: default pipeline calls CLOUD LLMs (DeepSeek summarize, Qwen-VL image
  descriptions; self-hosted variant still expects provider APIs) — violates invariant #4 on-prem; default
  parser = MinerU (we DROPPED it at the license gate); infra = Postgres+Redis+Milvus — replaces GBrain's
  ns-gated one-SQLite-per-tenant×product separation primitive; no JA/CJK support documented (we are
  Sudachi-first); chunks would not carry our bbox/char-span TRUST citation primitive; benchmarks are
  internal, no methodology. Per OSS=pattern-steal doctrine: the VALID idea is hierarchy retention —
  a deterministic `section_path` (heading-trail) per chunk derived from ingest's existing layout data
  (NO LLM, bbox TRUST intact) + path signal in GBrain retrieval fusion + optional offline 26B section
  summaries. Recorded as a POST-GA eval-gated GBrain enhancement (same gate as graph: only if eval shows
  recall/accuracy lift on the P5/P6 real-corpus baseline). Do NOT adopt the stack.
- **yuxinlu1/gemma-4-12B-coder-fable5-composer2.5 — downloaded + LIVE-TESTED 2026-06-16; DEV/EVAL coding model only, NEVER product.**
  Founder: "get this model in the WS, test it, + a system to easily switch models such that others stop." Facts (HF card): base
  google/gemma-4-12B-it; a **Python-coding distill** (Composer-2.5 + Fable-5 CoT); **Gemma Terms** (hobby, as-is); GGUF Q2_K/Q4_K_M/
  Q6_K/Q8_0, **no mmproj (text-only)**, 131K ctx; no benchmarks; **English-only (no JA)**; **NOT safety-aligned, reduced refusals.**
  Downloaded Q6_K (9.79GB) → `/mnt/d/models/gemma4-coder/`. **Live-tested on the WS (2 rounds, product down ~2min each, restored).**
  🔑 **CORRECTION (round 2, founder-prompted): the model DOES have Japanese.** Round-1's "JA empty" was a CONFIG BUG (no
  `--reasoning-format` + tiny max_tokens → this model reasons-first, so the answer went to reasoning / never emitted) — the SAME
  qwopus thinking-empty bug. With **KV-quant q8_0/q4_0 + `--reasoning-format deepseek` + generous max_tokens**: JA keigo business
  email = STRONG (お世話になっております…誠に勝手なお願いで恐縮ですが), grounded JA contract Q&A = PERFECT (「賃料の支払期限は毎月25日です」),
  coding excellent. **JA caveats:** drifts to EN on some JA prompts (1/3); KV-quant HALVED speed (~30 tok/s q8_0/q4_0 vs 67 tok/s f16).
  **A/B as a FAST-LANE alt vs qwopus** (same cited web-synthesis task, both grounded+cited+bilingual, comparable quality): qwopus
  **156 tok/s** vs coder **32 tok/s** → qwopus STAYS the fast-lane (5× faster at equal quality; the fast-lane is about speed).
  **VERDICT (corrected, data-backed): still NOT the product genius** — not for "no JA" (it has JA) but for **(a) no vision/mmproj**
  (the genius reads doc images/scans), **(b) not safety-aligned** (tenant/student drafting), (c) JA language-follow drift + a 12B's
  JA-depth < the 26B-A4B on the hardest enterprise reasoning. **And NOT a fast-lane win** (5× slower than qwopus). **Best home = the
  kaizen/forge DEV-LOOP coder** (EN coding excellent @ 67 tok/s f16) — its real strength. Registered as `coder` in the switcher (config:
  KV q8_0/q4_0 + reasoning-format deepseek). Source: huggingface.co/yuxinlu1/gemma-4-12B-coder-fable5-composer2.5-v1-GGUF.
  - **`ops/ws-llm-switch.sh` generalized 2026-06-16 → a MODEL REGISTRY w/ true mutual exclusion.** Every `switch` STOPS ALL GPU chat
    models first, then starts one (embed :8220 + rerank :8221 always up). Targets: `product` (genius+qwopus, the live default) · `genius`
    · `qwopus` · `north` · `coder` · `status` · `list`; generic `run_gguf()` so a new model = one case. ⚠ switching to an eval model
    (north/coder) takes the PRODUCT DOWN (GPU is full at ~48/49GB) — restore with `ws-llm-switch.sh product`. Bug fixed during the test:
    the qwopus restore required `-x` but ws-qwopus-fastlane.sh is committed 644 → now `-f` + `bash`.
- **microsoft/FastContext-1.0-4B-SFT — evaluated 2026-06-15; NOT a product model; optional kaizen/forge dev-loop accelerator.**
  Founder raised it. Facts (HF card): a CODE-REPOSITORY exploration subagent — parallel read-only READ/GLOB/GREP
  over a source tree → compact file-paths + line-ranges to a main coding agent; base Qwen3-4B-Instruct, 262K ctx,
  **MIT, NON-gated**; in Mini-SWE-Agent +5.5% SWE-bench resolution, −60% main-agent tokens. VERDICT: **no product
  fit** — SHINRAI is a JA+EN workspace, users never explore code; and our retrieval is bbox-anchored DOCUMENT RAG
  (GBrain), not code line-ranges. **Real fit = the internal dev loops** (kaizen reads the repo+logs to propose
  improvements; forge codes backlog tasks) — FastContext is purpose-built for exactly that and could make them
  faster/cheaper; 4B + MIT + non-gated → clean to run WS-side alongside the stack. But that's WORKSTATION dev tooling,
  NOT shipped to client boxes → niche, eval-gated, optional. The transferable PATTERN (cheap explorer subagent →
  compact citations → saves the expensive model's tokens) SHINRAI ALREADY runs (GBrain RAG + qwopus fast-lane +
  shinrai_read tools + C1 query-rewrite), so it validates the architecture more than it adds. Source: huggingface.co/microsoft/FastContext-1.0-4B-SFT.
- **DB ARCHITECTURE — STAY ON SQLITE (deep-research-verified 2026-06-15; do NOT migrate to Postgres).**
  Founder asked whether to move to Postgres+pgvector(+AGE) like the IDEABOX siblings. `/deep-research`
  (109 agents, 26 sources, 25 claims adversarially verified) returned a high-confidence STAY: at SHINRAI's
  scale (~thousands of vectors/ns) SQLite brute-force vector search = EXACT recall (Recall@20 1.0, no ANN
  tuning); file-per-(tenant×product) is the strongest Edu⟂Corp isolation primitive + the simplest restic
  backup unit; embedded/serverless = zero daemon/port for air-gapped per-client boxes (pgvector's OWN
  decision rule cedes "edge/local-first" to embedded SQLite); JA-FTS already solved (Sudachi mode-C +
  FTS5 BM25; sqlite-vaporetto exists as a drop-in). The verifier KILLED the main pro-Postgres claims 0-3
  (in-HNSW tenant filtering without a join; pgvector ANN-flexibility superiority; horizontal-scaling-as-
  decisive-reason; the Qdrant-vs-pgvector QPS figures). The ONE real SQLite limit = single-writer (even in
  WAL) → mitigated by WAL + busy_timeout + short write txns (Core BE already had it; GBrain nsstore now does
  too). OPEN empirical gate: write-contention at ~100 users was not benchmarked → extend ws-load-verify
  before declaring safe at the top of the range. ESCAPE HATCH (per-deployment only, if a client outgrows
  single-writer): consolidated Postgres + pgvector + pg_search(BM25) + PGroonga/Lindera(CJK), **schema-per-ns**
  (NOT row-level tenant_id — refuted), bge-m3 already self-hosted so no re-embed. Full report + findings:
  memory `db-architecture-decision-2026-06-15`. Roadmap: P10·E.
- **hermes-agent web search — re-evaluated 2026-06-15 (latest upstream); pattern-adopted, OURS exceeds core.**
  Founder: "check latest hermes agent updates · how well it does web search · implement all." Upstream =
  `github.com/NousResearch/hermes-agent` (MIT, v0.16.0 2026-06-06; our pin 68a997f is contemporary). FINDING:
  hermes CORE has **no** deep-research / multi-hop / reflection / planning / citation engine — research is
  emergent (web_search→web_extract chaining) or in a 3rd-party plugin (`hermes-web-search-plus`, multi-CLOUD,
  steal patterns only). **Our `web_research` (reflect-loop + genius-synth + bbox/[n] citations + on-prem
  SearXNG + per-turn web gate) EXCEEDS hermes core on depth + TRUST.** ADOPTED (MIT, on-prem-safe): the
  time-budgeted-research / keep-partial-results pattern (shipped: deep_research budget_s=75 + fetch deadline);
  the "call once, present" anti-redundancy nudge (deep tool-result note). DEFERRED (future, low marginal value
  vs what we have): size-tiered extract (we already cap text+bytes), raw-accessibility snapshot, the
  3-chokepoint injection scan + tool-output delimiter markers (we already UNTRUSTED-fence + scan_threats).
  REJECT: all cloud search/extract backends (Tavily/Exa/Firecrawl-cloud/xAI/Brave/DDGS) — invariant #4.
  Hermes real weakness (avoided here): the model browsing instead of searching → hallucinating (we route
  through web_research, gated). Sources: github.com/NousResearch/hermes-agent + /docs/.../web-search.
- **deepagents (langchain-ai) — evaluated 2026-06-12, NOT adopted as harness; pattern reference for P9·2+.**
  Founder raised github.com/langchain-ai/deepagents (MIT, 15k★, actively maintained — license CLEAN).
  It is a LangGraph-based agent RUNTIME (create_deep_agent → CompiledStateGraph) with middleware
  (planning, filesystem, summarization, subagents, skills, MCP). Verdict: replacing our vendored
  hermes runtime mid-P9 would be the highest-blast-radius move available for zero user value — the
  moat integration (contextvar tenant binding, mint-only tools, approval+clarify gateways, the
  BE↔runtime SSE contract, mutation-proven separation) lives IN the runtime we carry (ADR-0001 +
  P4·4 locked). Its feature set maps 1:1 onto what we ship or have queued (agent_plan frames,
  P9·2 delegate, vault lane, chat_summaries, skills toolset) — it validates the architecture.
  STEAL as reference: the middleware hook protocol (before-agent / wrap-model-call / wrap-tool-call)
  as the post-GA seam refactor shape, and its subagent budgeting ergonomics for P9·2 delegate.
  Also: adopting LangGraph wholesale violates OSS=pattern-steal. Sources: github.com/langchain-ai/
  deepagents, deepwiki.com/langchain-ai/deepagents (architecture/middleware pages).
- **OmniParse — evaluated 2026-06-11, NOT adopted; pattern-steal the single-entry ingest (shipped same day).**
  Founder raised github.com/adithya-s-k/omniparse (7.6k★, "one server, every format"). Verified blockers:
  repo is **GPL-3.0** (nothing GPL ships in our tree — the pdftoppm rule); its PDF lane is Marker/Surya
  whose model weights are **cc-by-nc-sa-4.0 with a <$5M revenue waiver** (the exact license-gate class
  that killed MinerU); README admits "non-English languages struggle" (we are JA-first — Sudachi +
  PaddleOCR-jpn det 2880 were chosen FOR dense JP); audio/video = Whisper *Small* (our kotoba-JA +
  large-v3-turbo are stronger); web lane = Selenium browser egress (we have SearXNG + guarded
  web_extract); Surya/Florence GPU lanes would contend with the 26B genius (ASR stays CPU by doctrine).
  Sources: github.com/adithya-s-k/omniparse (+ /blob/main/LICENSE, README).
  The VALID idea: ONE ingest entry point across modalities — implemented natively: BE /agent/ingest
  now routes audio extensions to the ASR sidecar (transcript → GBrain, same ns law); video lane
  queued P9·3+ (ffmpeg demux → same ASR path). Our sidecar already covers pdf/office/images/text-family.
- **DiffusionGemma 26B-A4B — evaluated 2026-06-11, NOT adopted (revisit when upstream matures).**
  Founder raised swapping the genius to `unsloth/diffusiongemma-26B-A4B-it-GGUF`. Verified blockers:
  llama.cpp support = DRAFT PR #24423 (CLI-only `llama-diffusion-cli`, NO llama-server /v1+SSE+tools,
  failing tests + CUDA crash report, awaiting ggerganov); GGUF repo ships NO mmproj (vision path dies);
  Google labels it EXPERIMENTAL with quality BELOW Gemma 4 and recommends Gemma 4 for production;
  Ollama support claim unverified (no library entry; dLLM issue #9474 open); SSE streaming semantics
  for 256-token block diffusion undefined; only OpenAI-compatible server today = vLLM FP8 (no GGUF).
  Re-evaluate when ALL of: PR #24423 merged WITH llama-server support · an mmproj ships ·
  tool-calling verified on a server runtime. Until then it may run as an eval-only side endpoint
  via `ops/ws-llm-switch.sh` (mutual exclusion), never as the product genius.
- **Qwopus3.5-4B-Coder-MTP (Jackrong) — LIVE-TESTED 2026-06-13, strong FAST-LANE candidate; adoption gated on the NO-TIERS decision (founder).**
  Founder raised it as a fast tier. Verified facts: base `Qwen/Qwen3.5-4B` (real, released 2026-03-02,
  multimodal family) · **Apache-2.0** (clean) · ships GGUF quants + a real `mmproj-F32.gguf` (645M) ·
  `ja` in language tags · self-reported "benchlocal" benchmarks = NOT credible (experimental community
  release, not safety-eval'd — ignored, ran our own). **Live-tested on the WS** (Q6_K 3.4G + mmproj on a
  temp llama-server :8004 in spare VRAM, genius untouched on :8003; ggml-org `LLAMACPP_IMAGE`, `--jinja`):
  • speed **90–152 tok/s** (~4–5× the 26B) • **tool-calling excellent** — correct `shinrai_send_email`
  call, valid JSON args, `finish=tool_calls` • `json_object` structured synth WORKS (valid JA triage
  classification) • **JA business email** = clean keigo (お世話になっております…何卒よろしく) • **RAG grounding** =
  correct answer + `[1]` citation in **23 tok / 0.3s** • **vision mmproj** reads real images (receipt line
  items). **Verdict:** legitimately capable, fast, clean-license fast-lane
  model — fits triage pre-pass · title-gen · `/suggest` · summaries · classification · kaizen/scout loops ·
  tool-routing. Does NOT replace the 26B genius for correctness-critical / deep-reasoning JA (grading
  nuance, exam authoring, legal tone) — a 4B's JA depth < 26B.
  **BLOCKER: introducing it = reversing the NO-TIERS sacred invariant (DECISIONS #6)** — that is the
  founder's strategic call, not a build decision. If no-tiers is revisited, wire it as a switchable second
  endpoint (extend `ops/ws-llm-switch.sh`; runs in spare VRAM alongside genius, no downtime) with a
  Core-side "fast-lane" router for the low-stakes surfaces above. GGUF staged at WS `/mnt/d/models/qwopus`.
  - **2026-06-14 FOLLOW-UP (thinking-ON fix + doc→HTML + bbox, founder explored "replace the doc pipeline").**
    🔑 **THINKING-ON RESOLVED — earlier "empty content" was a config bug, NOT a model defect.** Fix:
    launch with `--reasoning-format deepseek --reasoning-budget -1` (+ `--jinja`) and give an adequate
    `max_tokens` budget — the server then splits `<think>` into `reasoning_content` and emits the answer as
    `content`. Re-tested thinking-ON: JA email `finish=stop` reasoning=1417c + real content; RAG `毎月25日です。[1]`;
    KV quantized `-ctk q8_0 -ctv q4_0` like the genius. So thinking STAYS ON in any adoption.
    • **doc→HTML = a real strength**: fed a receipt image → faithful `<table>` with `<thead>/<tbody>`, colspan
      subtotals, correct line-items + totals. Vision+coding genuinely reconstructs document STRUCTURE well.
    • **bbox = FAILS the TRUST bar (upholds the sacred TRUST LAW).** Synthetic known-position IoU test
      (3 words, 800×600): the model emits Qwen-native `bbox_2d` but every box scored **IoU≈0** (coarse
      region only — systematically too low/narrow) under BOTH pixel and 0-1000-normalized interpretations.
      Caveat: raw llama.cpp/mtmd does NOT apply Qwen's processor coordinate-rescale, so this is the
      *deployment-relevant* result on OUR stack (llama.cpp), not a claim about Qwen-VL + HF transformers.
    **DECISION on "replace the entire doc pipeline with this model":** NO for citations — a VLM owning
    bboxes breaks the moat (click→highlight-rectangle TRUST). Deterministic extractors (LiteParse/ODL)
    REMAIN the source of truth for text + bbox. Also a VLM can hallucinate text during transcription,
    unlike deterministic OCR — it can't be the sole text source without a verbatim-fidelity eval. The VALID
    capture of the founder's insight: ADD Qwopus doc→HTML as an OPTIONAL structural-enrichment layer
    (tables-as-HTML in the grounding context to reduce structure hallucination by the genius), with
    citations STILL resolving to the deterministic bboxes — augment, don't replace. Eval-gate any adoption.
  - **2026-06-14 ADOPTED as the FAST-LANE for web-research synthesis (founder DIRECTED — NO-TIERS #6 reversed
    for low-stakes synthesis).** Sacred invariant #6 (one model, NO tiers) is now: ONE genius (26B, the
    correctness-critical brain) + ONE fast-lane (Qwopus 4B) for latency-sensitive, low-stakes synthesis ONLY.
    Wiring: `llm-qwopus` runs CO-RESIDENT on the GPU (:8004, ~4.2GB text-only, KV q8_0/q4_0, restart
    unless-stopped) alongside the genius (~28/49GB total; watch peak vs the 26B's 2×256K). `SHINRAI_FASTLANE_URL`
    (=http://127.0.0.1:8004/v1) is exported to the runtime by ws-product-deploy. The 26B stays the brain for
    grading/exams/legal-JA.
  - **2026-06-14 EXPANDED (founder: "connect the small model, superfast everything; qwopus thinking max for web
    research, no hallucinations") — SHIPPED + live-verified.** TWO surfaces, TWO settings:
    • **BE utility calls** (email triage · rolling summaries · `/suggest`) → fast lane **thinking-OFF** via the new
      `BE/src/lib/llm.ts` (genius lane + qwopus lane, fail-soft fallback to genius). Sub-second (0.3s probe). The
      BE reaches qwopus by the llm-stack-net SERVICE NAME `http://llm-qwopus:8080/v1` (compose var
      `SHINRAI_BE_FASTLANE_URL` — NOT the host export `SHINRAI_FASTLANE_URL`=127.0.0.1:8004, which is the
      RUNTIME's loopback and would be the container's own loopback if it leaked in). Also fixed: core-be wasn't
      reachably on llm-stack-net → its direct genius calls had been silently degrading.
    • **web_research synthesis** → fast lane **thinking-ON / MAX** (`enable_thinking:true`, 32k-token CEILING so
      reasoning is never truncated, top_k 6 sources). 🔑 **The earlier "thinking-ON spirals to empty" was a
      CONFIG bug, now RESOLVED**: the container's `--reasoning-format deepseek` + an adequate `max_tokens` budget
      make it emit reasoning to reasoning_content and the answer to content. PROVEN LIVE (grounded + cited, no
      hallucination): "Kubernetes 1.36.1 … User Namespaces GA [1][4]"; module e2e correctly distinguished a
      nav-menu source from a content source and refused to invent absent features. Qwopus context bumped
      16k→**64k** (`ops/ws-qwopus-fastlane.sh`, the now-as-code launcher; +1.5GB, genius safe) so the thinking
      budget is never clipped. TRADEOFF: web synthesis ~84s (thinking + co-residence contention) vs 11s
      thinking-off — founder chose depth-over-speed for web research; the keepalive holds the SSE; knobs:
      `SHINRAI_FASTLANE_THINKING` (default 1), `SHINRAI_FASTLANE_SYNTH_MAX_TOKENS` (32768), top_k. `_fastlane_synth`
      logs the finish=length truncation case so a non-empty-rate regression is observable.
  - **2026-06-14 GENIUS-SWITCH EVAL (founder asked "switch the genius to Qwopus, test with all docs") → VERDICT: DO
    NOT SWITCH. Keep the Gemma-26B as the genius; Qwopus stays the fast-lane.** Stood Qwopus up in genius-mode
    (128k ctx + mmproj vision + thinking-ON), co-resident with the live 26B (reversible, product never disrupted),
    and ran an 8-probe head-to-head judged by a 17-agent panel (2 judges/probe + synthesis). Result: **Qwopus won 0
    probes outright; the 26B won the 4 JA-depth probes (keigo email, grounded JA contract Q&A ×2, JA summary); the
    rest were TIES** — EN grounded reasoning (10/10), grading correctness, hallucination-guard (both refused to
    invent), tool-routing. **ZERO hallucination from either model on any probe** — the founder's max-thinking+grounding
    thesis HOLDS for grounding/safety/grading/routing, but a 4B's JA depth (keigo register, contract-nuance like
    computing ¥300,000 / the 転貸 conditional) trails the 26B — exactly the JA-enterprise moat. Switching = silent JA
    regression on grading/exams/legal tone (no alarm). So: 26B = brain; Qwopus = additive fast-lane (web research,
    triage, summaries, /suggest) where it ties + is faster. Any future correctness-critical routing to Qwopus is
    gated by a JA-depth eval on the P5/P6 real corpus (parity on keigo + grounded JA doc-QA required first). The
    eval-mode config (128k + vision) was KEPT as the fast-lane default — a real web-research grounding/vision upgrade
    (VRAM 30/49GB co-resident, safe). TRUST invariant unaffected: VLM bbox fails the bar in BOTH models regardless.
  - **2026-06-14 SELF-CORRECTING (reflexion) TIER — EVALUATED, NOT ADOPTED as a default.** Founder idea: a
    "genius self-correcting small model" (draft→self-critique→revise on Qwopus) as the default brain for "all other"
    work, 26B reserved for super-genius/reports. Built `llmSelfCorrect` (BE/src/lib/llm.ts, fail-soft: empty/NO-FIXES
    critique or empty revise → returns the draft) + a 3-way eval (plain vs reflexion vs 26B, 2 judges/probe).
    **Verdict: reflexion does NOT pay off as a live tier** — slower than the 26B (18–87s vs 3–14s), FRAGILE (keigo
    revise spiraled to EMPTY), and no net quality on hard tasks: matched the 26B on doc-QA/summary (where it beat
    plain by adding the ¥300,000 computation), but a NO-OP on grading (critique empty, byte-identical to draft) and
    REGRESSED on keigo (empty) + report-gen (thinner). In 3/5 probes the critique returned 修正不要/empty → the
    "gains" are mostly the draft. **FINAL ROUTING (data-backed, = what's already wired): 26B = reports · grading ·
    exams · free-form JA keigo · legal tone · external/high-stakes drafts · doc→HTML; PLAIN fast Qwopus (thinking-off,
    3–14s) = triage · /suggest · summaries · web-research synth · tool-routing · internal doc-QA. NO reflexion tier
    on any live/user-waiting surface.** `llmSelfCorrect` is kept ONLY for possible offline/background quality passes
    (with a max-token + ~15–20s wall-clock cap so it can never exceed the genius's own latency). Founder's 26B-for-
    deep / small-for-the-rest split is CONFIRMED — just with plain fast Qwopus, not reflexion.
- **OSS = pattern-steal, never code-lift** (auth especially). Internal-RAG adoption: lift Protocols/prompts,
  rebuild adapters on our models; PyMuPDF(AGPL)/MinerU dropped; ODL pinned ==2.4.7 (license gate C1).
- **Hybrid grounding** with explicit ACTION POLICY (prompt changes re-verified on knowledge AND action queries).

## 5. HARD-WON GOTCHAS (the expensive ones — carried forward)
**LLM/genius:** Ollama app injects 256K ctx (use per-model num_ctx Modelfiles); gemma4 QAT thinking control =
`reasoning_effort:none` on /v1 (NOT chat_template_kwargs — poisons); on llama.cpp/jinja `reasoning_effort:none`
does NOT stop thinking — give raw synth calls ≥4k tokens (CoT stays in `reasoning_content`); think_again
deepening = net-harmful on small/capped models; depth does NOT need thinking; restart genius + clear pycache
after model changes; `uv run python -m uvicorn` (stale-shebang trap).
**FE:** Next rewrites are BAKED AT BUILD — proxy targets must be build args (`CORE_API_PROXY_TARGET`);
`docker compose build` may cache-hit stale FE layers — use `--no-cache` for FE source changes; verify deploys
via chrome behavior, never bundle greps; stale `.next` → rm + restart; multer originalname is latin1;
`Number(null)===0` clamps missing localStorage keys; chrome `fill` vs React onChange (native setter + input event);
chrome `upload_file` needs workspace-root paths + may not fire FE file-chooser handlers (use curl -F + session token);
a `/send/i` selector can hit "Approve & Send" — use exact aria-labels.
**Sidecar/Python:** subprocess engines must be DIRECT children with `timeout=` (the ODL JVM hang);
sync parse on the event loop wedges /health → `run_in_threadpool`; paddle needs libgomp1+libgl1+libglib2.0-0
on slim; bake OCR models at build AS the runtime user (zero runtime egress); density-gate OCR (~150 chars/page);
✅ CLOSED (P4·6 step 4): the HIGH pixel-cap finding — `ingest/shinrai_ingest/guards.py check_pixel_budget()` (per-page budget pre-render) + PIL MAX_IMAGE_PIXELS hard ceiling; huge-MediaBox DoS fixture proves rejection.
**Moat/separation:** DB walls ≠ API gates (mutation-prove both directions); pending approvals must be
BE-persisted (FE context dies on reload); approval tokens stored byte-intact, signature = the only authorization.
**Rerank (G4, contract verified live):** `POST http://rerank-baseline:8221/rerank {query, passages[], top_n?}`
→ `{results:[{index,score}]}` (bge-reranker-v2-m3; JA discrimination 0.9994 vs 0.0001).
**OCR (G3, validated):** PaddleOCR-jpn det_limit_side_len=2880 (default 960 near-zeroes dense JP);
paddleocr==2.10.0 + paddlepaddle==3.3.1; pypdfium2 raster (pdftoppm is GPL — never ship);
JP-scan char-bigram recall 0.907 @16s/page; born-digital fast path 0.3s.

## 6. FOUNDER & ENVIRONMENT
- **Founder Shivashish** (kunio.goto@ideabox-it.com) — vision + strategic override; voice-mode prompts
  (read for intent); maximum autonomy; terse action-first reporting; no-ego, ship-everything.
- Mac M5/24GB (thin terminal) · WS `shristyverse-win` RTX 6000 Ada 48GB/128GB/~26TB, WSL2 Ubuntu-24.04 user `dev`,
  SSH BatchMode OK. Corporate SSL bundle `~/.certs/claude-ca-bundle.pem` for HTTPS code.
- Core login: `/login` is EN/JA email+password only. Public signup and the retired shared demo identity stay disabled;
  operator bootstrap credentials are file-backed and version-bound. Scoped sub-only tokens are reserved for explicit
  ops smoke paths and are product-bound (`corporate` or `education`).
- IDEABOX Internal-RAG source: `~/Desktop/IDEABOX/RAG/internal-rag` (survived — pattern source for P5).

## Learned User Preferences

- Dual-agent team: Cursor (Composer) = project manager / WS deploy-verify; Claude Code (Fable 5) = Mac implementation engineer — bounded slices with explicit PM go only; do not dump bulk onboarding or multi-step playbooks in one message.
- When `STATUS.md` and `ROADMAP.md` disagree on phase numbering, follow `STATUS.md`.
- The live product GPU stack co-residents genius (:8003) + qwopus (:8004) + Qwen3.5-9B vision (:8009) via `ops/ws-llm-switch.sh product`; other registry targets (north/coder/ernie/genie) remain mutually exclusive and take the product down — always restore with `ws-llm-switch.sh product`.
- After verified product/deploy work, always commit and push to both remotes without asking; PM has full autonomy for merge, deploy, and MOAT_SECRET auto-provision (founder need not know the secret). Skip only hook-state/cursor cruft and secrets.
- Compulsory workflows (greploop, claude-code-supervisor) run one-by-one in sequence, not batched.
- Mac is a thin dev terminal only — live product, GPU stack, and OAuth run on WS; keep local MCP/Claude Code/Chrome load minimal; verify UI at live product-scoped URLs on `shinrai.shristyverse.com` (`/corporate/*`, `/education/*`, `/factory/*`), not local `npm run dev`/docker.
- UI/FE work is not done until committed, pushed to origin main, WS-deployed, and visible on live product-scoped URLs; sign-off requires live browser verify on product-scoped routes. `docs/DESIGN-LANGUAGE.md` is the binding craft contract — redesign pages one-by-one as agent cockpits (§1: what is mine · what needs me · one-tap genius actions). Factory operator surfaces treat users as professionals: no duplicate RFQ-flow step rails (sidebar + page banners), no onboarding-style workflow banners; Sketch uses a compact single-row toolbar with status inline. Sketch Review/clarify must size dynamically to the work (all holes/features, not a fixed plate+1-hole form), stay in sync with Extracted Spec (prefer labeled dims over collapsed entity sizes), and auto-minimize when status is `ready` (Edit reopens); never leave a silent Generate-design no-op.
- Email and Calendar cockpits should mirror Gmail edge-to-edge layout (toolbar with working prev/next + essential actions only, list/reader split, full-bleed reader; omit redundant page titles when side nav shows context). Inline email AI overview/summarize is OK in reader chrome (same fast-lane AI) but must not duplicate AssistantDock or add a separate agent rail; remove stale, non-working, or non-functional controls (including bulk-select checkboxes until select-all works). Email reader = unified scroll surface (Reply/Forward scroll with body; forward without AI; theme-matched HTML iframe, not a white card).
- Meeting transcriptions, email AI overviews/summaries, calendar event copy, and generated minutes follow the selected UI locale (`ja`/`en`); agent chat responses mirror the query language; AI-drafted email replies follow the source email's language until the user explicitly requests otherwise. Factory RFQ cockpit (locked exhibition design) uses discrete JA/EN UI language selection — chrome follows the locale switch, not mixed-language labels on one screen.
- Workstation-side stack (memory, models, DB, prompts, agents) should be genius-architected: fail-closed, observable, locale-correct, on-prem-only for tenant data. Evolve Factory in-place via Pipeline A strangler (`FACTORY_PIPELINE_MODE=pipeline_a`) — do not full-scrap the RFQ cockpit, moat, FE, or eval harness. FACTORY CAD = deterministic drawing parse → constraint graph → SketchIR → verify → CadQuery/STEP (VLM proposal-only fallback + 26B QA reverify) — not raw model-emitted SCAD; CAD-J-space (primitives→constraints→features→executable CadQuery/STEP) is the target internal workspace, not a magical VLM “see→invent solid” path. Factory tier gates: prefer API eval (`ops/ws-factory-pixelrag-tier-eval.sh`) + small `--limit 3` / 1-doc-per-tier browser smoke over serial 30-doc browser runs (~10–12h); never restart `shinrai-factory` mid-browser-run; clear overlapping factory jobs / hung Unlimited-OCR before gates (GPU contention looks like “Failed to fetch” / endless extracting). Pipeline A runs on ingest OCR before PixelRAG when ready; PixelRAG+Qwen9B page fusion is the main pre-3D time sink — emit/render is fast once IR is good. Quote/order forms without drawable geometry fast-path to `form_only_no_drawing` clarify. Customer handwriting/notes/crossed-out corrections should be classified separately from labeled geometry and clarified in the Factory assistant chat for operator verify before IR commits. Factory **Run sample** must load verified `handwritten-sketch` eval corpus fixtures (IR + PNG + SCAD emit pass) via the `/samples` API — never hardcoded fake inline IR. Sketch uploads must never show misleading placeholder 3D CAD when vision/OCR cannot infer geometry — surface honest `needs_review`/`vision_degraded` errors instead. Operator **Generate design** must re-verify on submit (never resubmit a stale failed `verify_report`); best-estimate underfit CAD after confirm is not quote-ready when cutouts/hole patterns are missing.
- Corporate, Education, and FACTORY SKUs must stay separate products with shared chrome patterns and shell/agent UI parity; manufacturing surfaces (Drawings/Sketch/Quotes/Factory Email) belong under FACTORY only, not Corporate/Education, and never surface sibling-product branding (sarkaar, hermes) in the SHINRAI client.
- Never paste credentials or app passwords in chat or git. The Core bootstrap password belongs only in its bounded
  operator secret file; tenant-private IMAP/OAuth secrets remain in validated WS `~/.shinrai/product.env`.

## Learned Workspace Facts

- WS canonical repo checkout: `/home/dev/projects/shinrai-ws` — use for ops scripts and `.env`; avoid relying on `/mnt/d` paths alone in deploy/smoke scripts. Client-site split: `deploy/product` = CPU product plane (core-fe, core-be, GBrain); `deploy/llm-stack` = GPU model plane (LLM, embed, rerank, ASR, ingest) — thin user clients talk only to Core, never model services; see `docs/CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md`.
- **`ops/ws-llm-switch.sh` = the model REGISTRY** (mutually exclusive eval targets, tracked in `~/.shinrai/active-llm`; every switch STOPS ALL GPU chat models first). Targets: `product` (genius :8003 + qwopus :8004 + qwen9b :8009 = the live default) · `genius` (Gemma 4 26B-A4B QAT+mmproj, the JA-深 brain) · `qwopus` (4B fast-lane) · `qwen9b` (Qwen3.5-9B vision :8009 — doc markdown + Factory SketchIR Worker; `ops/ws-qwen9b-vision.sh`) · `north` (Cohere North-Mini-Code, coding eval) · `coder` (gemma-4-12B-coder Q6_K @ `/mnt/d/models/gemma4-coder/`, DEV/EVAL coding ONLY — English, not safety-aligned, never product) · `status` · `list`. ⚠ switching to north/coder takes the PRODUCT DOWN (GPU full ~48/49GB) — restore with `ws-llm-switch.sh product`. Always-on utilities (not switched): bge-m3 embed :8220, bge-reranker-v2-m3 :8221, kotoba-whisper + faster-whisper-large-v3-turbo ASR :8211.
- P6/P7 live on public domains (`shinrai.shristyverse.com`, `shinrai-api.shristyverse.com`) via containerized cloudflared on `shinrai-net`; FE product-scoped routes `/corporate/*`, `/education/*`, `/factory/*` (legacy flat paths redirect; login → `/{product}/assistant`); Factory nav is Assistant · Email · Cases (RFQ cockpit) · Sketch · Quotes · Files · Brain · Approvals, with `/factory/drawings` redirecting to `/factory/cases` and `/corporate/drawings` + `/education/quotes` redirecting to Factory; `/factory/calendar` redirects to Corporate; federated Spotlight omnisearch (`GET /agent/search`, header pill / ⌘K, portaled overlay); BE `CORS_ORIGIN=https://shinrai.shristyverse.com`; CF Public Hostnames → `http://core-fe:3137` (FE) and `http://core-be:3001` (BE) on `shinrai-net` — not `host.docker.internal`.
- Core production login is email+password via `POST /auth/login`; `POST /auth/signup` is a mutation-free retirement
  response. Boot provisioning requires operator email plus the bounded password file and creates only Corporate and
  Education memberships. Every password JWT carries the current `auth_version`, and `/auth/switch-product` rechecks
  that version plus the target membership before minting. Stale JWTs in `localStorage` (`shinrai.session`) cause
  `/agent/*` 401s, so FE clears expired tokens via `sessionAuth.ts`, routes `/agent/*` through `apiFetch`, and redirects
  on 401. Factory is standalone and is not a Core auth product.
- P10·F1 crash-consistent SQLite backup: `ops/ws-sqlite-consistent-backup.sh` (online `.backup` API) stages clean copies to `~/.shinrai/db-snapshots` for restic; wired into campus-backup.
- Production FE `Dockerfile.fe` bakes `CORE_API_PROXY_TARGET=http://core-be:3001` at build (Next rewrites; loopback breaks in compose). Long-running browser uploads (`/agent/ingest`, meeting audio) must bypass this proxy and hit `NEXT_PUBLIC_SHINRAI_API_BASE` directly via `agentApiBase()` in `coreClient.ts` — the rewrite drops multi-minute OCR ingest with ECONNRESET → opaque 500.
- Moat approval tokens omitted from `approval_draft` SSE; FE approves by `draft_id` only (token persisted in DB). `SHINRAI_MOAT_SECRET` auto-generates in WS `~/.shinrai/product.env` on first deploy; JWT/moat secrets must be ≥32 chars at boot (runtime env, not FE image layers).
- WS `git pull` via Forgejo localhost hangs; deploy via Mac→WS git bundle piped into WSL (`cat bundle | ssh shristyverse-win "wsl.exe ... 'cat > /tmp/shinrai-deploy.bundle'"` — scp to Windows `/tmp` does NOT reach WSL) + `SHINRAI_SKIP_GIT_PULL=1 bash ops/ws-product-deploy.sh`; FE source changes need `docker compose ... build --no-cache core-fe`. Hermes agent runtime gateways must bind **`0.0.0.0`** (`SHINRAI_RUNTIME_BIND_HOST`, default in `mk-home.sh` + `ws-runtime-resync.sh`) so Docker `core-be` reaches `:8801–8805` via `host.docker.internal`/`172.17.0.1`; stale **socat** on `172.17.0.1:8801–8805 causes container **`fetch failed`** / **401 Invalid API key** — clear via `ops/ws-runtime-kill-socat.sh` or bind-all resync (`ops/ws-runtime-bind-all-fix.sh`). Key desync alone → `SHINRAI_WS_ROOT=/home/dev/projects/shinrai-ws bash ops/ws-runtime-resync.sh` as user `dev` (not root).
- FACTORY is its own product data plane: core users/memberships stay in core DB, but factory product data uses `SHINRAI_FACTORY_DB_PATH` (default `{core_dir}/factory/shinrai.db`), separate blob storage, separate `gbrain-factory:8210` volume/service, factory-scoped Gmail OAuth/email sync, and `SHINRAI_AGENT_RUNTIME_URL_FACTORY` (runtime `:8805`).
- P8·4 Google OAuth live (four Gmail/Calendar moat executors; inline Connect on Settings/Email/Calendar; callback `https://shinrai-api.shristyverse.com/agent/oauth/google/callback`). App creds live in WS `~/.shinrai/product.env`; mailbox linking requires manual Connect Google in a normal browser — Google blocks automated sign-in. Gotchas: `redirect_uri_mismatch` = GCP Authorized redirect URIs; `invalid_client` = refresh client secret + restart `core-be`.
- Email/meetings pipeline: sandboxed email iframe CSP must allow `https:` passive img/font/style loads (sandbox still blocks scripts); Gmail parser compares `mimeBase()` only so `text/html; charset=UTF-8` matches; email triage/overview cache keys on `output_locale` and re-generates on UI-locale mismatch; BE classify/triage/overview use signature prompts in `prompts.ts` via `buildMessages`; meeting ASR upload passes UI locale and minutes follow session language; empty calendar window opens ad-hoc meeting workspace; `GET /agent/files/:id/audio` ffmpeg-transcodes exotic recording formats (incl. iPhone `.qta`) for HTML5 playback.
- FACTORY sketch CAD pipeline (`projects/shinrai/factory/`; sidecar **`factory:8420`** / host `:8420`): **Pipeline v2 default** `FACTORY_PIPELINE_MODE=pipeline_a` (rollback `fugu_legacy`). **Spine:** `vision/dispatch.py` → `engineering_parser/` → `kernel/constraint_graph.py` + `ir_from_constraints.py` → `verify` + `qa_drawing.py` → emit; Qwen3.5-9B VLM only when confidence < `FACTORY_PIPELINE_A_MIN_CONF` (0.72). **Doc lane:** PixelRAG (`FACTORY_DOC_LANE=pixelrag`) deferred until Pipeline A ingest-OCR pass fails — then Unlimited-OCR + per-page Qwen9B fusion; complex PDFs cap `FACTORY_PIXELRAG_COMPLEX_MAX_PAGES=12`. **P5.4 bend kernel shipped:** SketchIR `sheet_bend` op + L-profile polygon IR; `verify.py` no longer blocks formed parts when bend ops present. **Timeouts:** `FACTORY_PIPELINE_TIMEOUT=1800` (BE + FE `waitForFactoryJob` poll `1_800_000` ms). **STEP:** `emit_cadquery.py` AP242 with fail-soft fallback to default STEP export. SketchIR **holes live in `features[]`**, not `entities[]`; **26B genius on `:8003`** owns designer brief + QA reverify; **Qwen9B on `:8009`** = doc Worker + VLM fallback (`ops/ws-qwen9b-vision.sh`). `clarify_policy.py` soft vs hard blockers; `needs_clarify`/hard blockers skip SCAD/render; no placeholder plate IR when geometry unknown. Operator edit/Generate must **re-verify** (stale `verify_report` on PATCH → silent 422/`needs_clarify` with empty UI). Prefer larger labeled plate dims over collapsed entity sizes; reject implausible hole Ø (spacing misread as diameter). Panel/plate wording must not force shaft from hole-diameter lists; operator mode = Flat plate / Revolved / Polygon + confirm can soften underfit for best-estimate emit. **Tier eval:** API `ops/ws-factory-pixelrag-tier-eval.sh`; browser serial gate `ops/browser-factory-tier-verify.mjs` (~12–30 min/doc, ~10–12h for 30 docs) — prefer 1-doc-per-tier smoke when GPU is contended. **Manufacturing truth** = SketchIR→deterministic CAD→STEP/DXF/OpenSCAD; mesh preview eval-only. Exhibition target = RFQ cockpit (email→case→GBrain→CAD review→mitsumori→moat→send). Known gaps: eng-parser/OCR still underfit slots/full hole patterns on standard/complex; clarify UX historically felt “same for every doc” when bound to broken plate+1-hole IR; `FactoryToleranceTable` low contrast on dark viewport.
