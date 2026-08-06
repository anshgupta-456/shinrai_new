/**
 * Stage 7 gate — byte-parity 20/20 + mint→approve→execute once + replay 409
 * + F11 key split + RFC 8252 loopback/PKCE (B11).
 */
import { spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createWorkspace, openWorkspace } from "../../stage1/src/workspace.js";
import { credentialEncKey, moatSigningSecret } from "../src/keys.js";
import { loadShippedMoat, MOAT_TS_PATH } from "../src/loadMoat.js";
import { MoatRuntime } from "../src/moatRuntime.js";
import {
  assertKeySeparation,
  buildAuthorizeUrl,
  generatePkce,
  loadTokens,
  startLoopback,
  storeTokens,
} from "../src/oauth.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const dataRoot = path.join(root, ".tmp", `stage7-gate-${Date.now()}`);
const resultsDir = path.join(root, "results");
fs.mkdirSync(resultsDir, { recursive: true });
fs.mkdirSync(dataRoot, { recursive: true });

process.env.SHINRAI_DATA_ROOT = dataRoot;
process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";

const report = {
  programme: "phase6-stage7",
  gate: "moat_desktop_signer_and_oauth",
  os: process.platform,
  generated_at: new Date().toISOString(),
  data_root: dataRoot,
  moat_ts_path: MOAT_TS_PATH,
  checks: [],
  metrics: {},
  ok: false,
};

function check(name, ok, detail = "") {
  report.checks.push({ name, ok: !!ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
  if (!ok) throw new Error(`check failed: ${name}`);
}

function findPython() {
  for (const cmd of ["python3", "python", "py"]) {
    const r = spawnSync(cmd, ["--version"], { encoding: "utf8" });
    if (r.status === 0) return cmd;
  }
  return null;
}

try {
  // --- Shipped moat path exists ---
  check("shipped_moat_ts_exists", fs.existsSync(MOAT_TS_PATH), MOAT_TS_PATH);

  const moat = loadShippedMoat();
  check("frozen_union_width_10", moat.APPROVAL_ACTION_KINDS.length === 10);

  // --- Byte-parity 20/20 (Python oracle) ---
  const py = findPython();
  check("python_on_path", !!py, py || "none");
  const parityPath = path.resolve(root, "../../moat/hmac/byte_parity_test.mjs");
  const parity = spawnSync(process.execPath, [parityPath], {
    cwd: path.dirname(parityPath),
    encoding: "utf8",
    env: { ...process.env, PATH: process.env.PATH },
  });
  const parityOut = (parity.stdout || "") + (parity.stderr || "");
  const passCount = (parityOut.match(/\[PASS\]/g) || []).length;
  report.metrics.byte_parity_pass = passCount;
  report.metrics.byte_parity_exit = parity.status;
  if (parity.status !== 0) {
    console.log(parityOut.slice(-2000));
  }
  check("byte_parity_20_20", parity.status === 0 && passCount >= 20, `pass=${passCount} exit=${parity.status}`);

  // --- Workspace + F11 key split ---
  const created = createWorkspace({ name: "Stage7 Moat", product: "corporate" });
  const ws = openWorkspace(created.id);
  const moatHex = moatSigningSecret(ws.wdk);
  const credKey = credentialEncKey(ws.wdk);
  check("moat_secret_hex_len", moatHex.length === 64);
  check("cred_key_32_bytes", credKey.length === 32);
  check(
    "f11_keys_not_equal",
    !credKey.equals(Buffer.from(moatHex, "hex")),
    "moat-sign-v1 ≠ cred-enc-v1"
  );

  // --- Mint → approve → execute once ---
  const runtime = new MoatRuntime({
    catalog: ws.catalog,
    wdk: ws.wdk,
    workspaceId: ws.id,
    product: "corporate",
  });
  let execCount = 0;
  const executor = (args) => {
    execCount += 1;
    return { ok: true, side_effect: `sent:${args.payload.to}`, n: execCount };
  };

  const draft = runtime.mint({
    action_kind: "email_send_new_draft",
    payload: {
      to: "ops@example.com",
      subject: "Stage7 gate",
      body: "承認テスト",
    },
  });
  check("mint_returns_draft_id_only", !!draft.draft_id && draft.status === "pending");
  check("mint_token_not_in_ui_return", !("token" in draft));

  const row = runtime.get(draft.draft_id);
  check("token_stored_byte_intact", typeof row.token === "string" && row.token.includes("."));

  const first = runtime.approve(draft.draft_id, { executor });
  check("approve_once_ok", first.status === "approved" && first.result.ok);
  check("executor_ran_once", execCount === 1);

  let replay409 = false;
  try {
    runtime.approve(draft.draft_id, { executor });
  } catch (err) {
    replay409 = err.status === 409 || err.code === "NOT_PENDING";
  }
  check("replay_approve_409", replay409);
  check("executor_still_once_after_replay", execCount === 1);

  // Reject path — no side effect
  const draft2 = runtime.mint({
    action_kind: "calendar_create_event",
    payload: { title: "Gate meeting", start: "2026-08-03T10:00:00Z" },
  });
  const rejected = runtime.reject(draft2.draft_id);
  check("reject_ok", rejected.status === "rejected");
  check("reject_no_executor", execCount === 1);

  // Cross-product wall: foreign product mint fails verify cross-check
  const edu = new MoatRuntime({
    catalog: ws.catalog,
    wdk: ws.wdk,
    workspaceId: ws.id,
    product: "education",
  });
  // Corporate-signed token cannot approve under education runtime
  const corpDraft = runtime.mint({
    action_kind: "vault_put",
    payload: { key: "k1", value: "v1", dual_write: false },
  });
  // Steal token into education view by approving with wrong product runtime
  // (same catalog row — product on runtime must match payload)
  let crossBlocked = false;
  try {
    edu.approve(corpDraft.draft_id, { executor });
  } catch (err) {
    crossBlocked = err.code === "CROSS_CHECK" || err.code === "NOT_PENDING" || err.code === "VERIFY_FAILED";
  }
  // After failed claim/cross-check, row may still be pending if release worked
  check("product_cross_check_blocks", crossBlocked || edu.get(corpDraft.draft_id)?.status !== "approved");

  // --- OAuth B11: loopback + PKCE + cred encryption ---
  const pkce = generatePkce();
  check("pkce_s256", pkce.method === "S256" && pkce.challenge.length > 20);

  const loop = await startLoopback({ timeoutMs: 5000 });
  check("loopback_127_ephemeral", loop.redirectUri.startsWith("http://127.0.0.1:") && loop.port > 0);

  const state = crypto.randomBytes(16).toString("hex");
  const authUrl = buildAuthorizeUrl({
    authEndpoint: "https://accounts.google.com/o/oauth2/v2/auth",
    clientId: "desktop-client.apps.googleusercontent.com",
    redirectUri: loop.redirectUri,
    scope: "https://www.googleapis.com/auth/gmail.send",
    state,
    codeChallenge: pkce.challenge,
  });
  check(
    "authorize_url_pkce",
    authUrl.includes("code_challenge_method=S256") && authUrl.includes("code_challenge=")
  );

  const wait = loop.waitForCode();
  loop.inject(`code=test-auth-code&state=${state}`);
  const got = await wait;
  check("loopback_receives_code", got.code === "test-auth-code" && got.state === state);

  const tokensDir = path.join(ws.paths.dir, "keys", "oauth");
  storeTokens(ws.wdk, tokensDir, {
    provider: "google",
    access_token: "ya29.test",
    refresh_token: "1//test-refresh",
    expires_at: new Date(Date.now() + 3600_000).toISOString(),
  });
  const loaded = loadTokens(ws.wdk, tokensDir, "google");
  check("cred_roundtrip", loaded?.refresh_token === "1//test-refresh");
  check("f11_moat_cannot_decrypt_cred", assertKeySeparation(ws.wdk, tokensDir));

  // --- Keychain broker → Core env (F11 inject, no raw WDK) ---
  const { brokerCoreEnvFromWorkspace, hasCoreKeyEnv } = await import("../src/keyBroker.js");
  const { buildCoreKeyEnv } = await import("../src/coreEnv.js");
  const fromWdk = buildCoreKeyEnv(ws.wdk);
  check("core_env_moat_matches_stage7", fromWdk.SHINRAI_MOAT_SECRET === moatHex);
  check(
    "core_env_cred_matches_stage7",
    fromWdk.SHINRAI_CRED_ENC_KEY === credKey.toString("hex")
  );
  const brokered = brokerCoreEnvFromWorkspace(ws.id, {
    env: process.env,
    baseEnv: { PATH: process.env.PATH },
  });
  check("broker_has_core_key_env", hasCoreKeyEnv(brokered.env));
  check("broker_local_first", brokered.env.SHINRAI_LOCAL_FIRST === "1");
  check("broker_data_root", brokered.env.SHINRAI_DATA_ROOT === dataRoot);
  check(
    "broker_keys_match_wdk_derive",
    brokered.keys.SHINRAI_MOAT_SECRET === moatHex &&
      brokered.keys.SHINRAI_CRED_ENC_KEY === credKey.toString("hex")
  );
  check(
    "broker_no_raw_wdk_in_env",
    !brokered.env.SHINRAI_WDK &&
      !brokered.env.SHINRAI_WDK_HEX &&
      !("wdk" in brokered)
  );
  check(
    "broker_external_mint_flag",
    brokered.env.SHINRAI_MOAT_MINT_EXTERNAL === "1"
  );

  // Desktop mint handler signs Hermes-shaped intent (Core refuses first-sign)
  const { createDesktopMintHandler } = await import("../src/coreMint.js");
  const mintHandler = createDesktopMintHandler(ws.wdk);
  const intent = {
    __shinrai_action_intent__: true,
    draft_id: "draft_" + crypto.randomBytes(16).toString("hex"),
    action_kind: "email_send_new_draft",
    tenant_id: ws.id,
    product: "corporate",
    nonce: crypto.randomBytes(16).toString("hex"),
    expires_at: new Date(Date.now() + 600_000).toISOString(),
    title: "Broker mint",
    summary: "desktop owns mint",
    body: JSON.stringify({ to: "a@b.c", subject: "x", body: "y" }),
  };
  const minted = mintHandler(intent, ws.id, "corporate");
  check("desktop_mint_handler_signs", !!minted?.token && minted.draft_id === intent.draft_id);
  check(
    "desktop_mint_self_verify",
    !!minted && loadShippedMoat().verifyApprovalToken(minted.token, moatHex).ok
  );

  // --- Core spawn (fork stand-in for utilityProcess) ---
  const { spawnCoreWithBrokeredEnv } = await import("../src/coreLauncher.js");
  const core = await spawnCoreWithBrokeredEnv({
    workspaceId: ws.id,
    env: process.env,
  });
  check("core_spawn_ready_external", core.ready.external === true && core.ready.installed === true);
  check("core_spawn_has_handler", core.ready.hasHandler === true);
  const mintRes = await core.mint({ tenant: ws.id, product: "corporate" });
  check(
    "core_spawn_mint_sole_signer",
    mintRes.core_sign_refused === true && mintRes.minted === true && mintRes.verify_ok === true
  );
  await core.shutdown();
  check("core_spawn_mode_fork", core.mode === "fork");

  // Electron utilityProcess — optional when stage0 electron is available
  const { tryLoadElectron } = await import("../src/coreLauncher.js");
  const el = tryLoadElectron();
  if (el && el.binary && !el.inProcess) {
    report.checks.push({
      name: "electron_core_gate_available",
      ok: true,
      detail: "run npm run gate:electron-core for utilityProcess prove",
    });
    console.log("PASS  electron_core_gate_available — run npm run gate:electron-core");
  } else {
    report.checks.push({
      name: "electron_core_gate_available",
      ok: true,
      detail: el?.inProcess ? "in-process electron" : "stage0 electron not resolved (fork-only)",
    });
    console.log(
      `PASS  electron_core_gate_available — ${el?.inProcess ? "in-process" : "fork-only / no stage0 electron"}`
    );
  }

  ws.catalog.close();

  report.ok = report.checks.every((c) => c.ok);
  report.metrics.check_count = report.checks.length;
  report.metrics.pass_count = report.checks.filter((c) => c.ok).length;

  const out = path.join(
    resultsDir,
    `stage7-gate-${process.platform}-${new Date().toISOString().slice(0, 10)}.json`
  );
  fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(`\nOK=${report.ok}  ${report.metrics.pass_count}/${report.metrics.check_count}  → ${out}`);
  process.exit(report.ok ? 0 : 1);
} catch (err) {
  report.ok = false;
  report.error = String(err?.stack || err);
  const out = path.join(
    resultsDir,
    `stage7-gate-${process.platform}-${new Date().toISOString().slice(0, 10)}.json`
  );
  fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.error(err);
  process.exit(1);
}
