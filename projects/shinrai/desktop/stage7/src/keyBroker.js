/**
 * Keychain broker → Core env (Stage-7 wedge).
 *
 * Electron main (or a hermetic harness) calls this after OS unlock:
 *   device.wrapped → device key → unwrap workspace wdk.wrapped → derive
 *   moat-sign + cred-enc → return child env for Core.
 *
 * The returned env never contains the raw WDK or device key.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import { loadOrCreateDeviceKey, unwrapWdk, wrapWdk } from "../../stage1/src/keys.js";
import { dataRoot, devicePaths, workspacePaths } from "../../stage1/src/paths.js";
import { ulid } from "../../stage1/src/ulid.js";
import { openWorkspace } from "../../stage1/src/workspace.js";
import { buildCoreKeyEnv, mergeCoreLaunchEnv, hasCoreKeyEnv } from "./coreEnv.js";

export { buildCoreKeyEnv, mergeCoreLaunchEnv, hasCoreKeyEnv };

/**
 * Seed device + wrapped WDK without opening SQLCipher/catalog (Electron-safe:
 * no better-sqlite3 native load in the Electron main ABI).
 */
export function seedWorkspaceForBroker({
  name = "Broker workspace",
  product = "corporate",
  env = process.env,
} = {}) {
  const root = dataRoot(env);
  const dp = devicePaths(root);
  fs.mkdirSync(dp.keysDir, { recursive: true, mode: 0o700 });
  fs.mkdirSync(dp.workspacesDir, { recursive: true, mode: 0o700 });
  if (!fs.existsSync(dp.deviceJson)) {
    fs.writeFileSync(
      dp.deviceJson,
      JSON.stringify(
        {
          device_id: ulid(),
          install_id: ulid(),
          app_version: "0.1.0-stage7-broker",
          created_at: new Date().toISOString(),
          platform: process.platform,
        },
        null,
        2,
      ) + "\n",
      { mode: 0o600 },
    );
  }
  const deviceKey = loadOrCreateDeviceKey(dp.deviceWrapped, env);
  const id = ulid();
  const wp = workspacePaths(root, id);
  fs.mkdirSync(wp.dir, { recursive: true, mode: 0o700 });
  const wdk = Buffer.from(
    crypto.hkdfSync(
      "sha256",
      crypto.randomBytes(32),
      Buffer.from(id, "utf8"),
      Buffer.from("wdk-v1"),
      32,
    ),
  );
  fs.writeFileSync(wp.wdkWrapped, wrapWdk(deviceKey, wdk), { mode: 0o600 });
  wdk.fill(0);
  fs.writeFileSync(
    wp.manifest,
    JSON.stringify(
      {
        id,
        name,
        product,
        created_at: new Date().toISOString(),
        broker_seed: true,
      },
      null,
      2,
    ) + "\n",
    { mode: 0o600 },
  );
  return { id, paths: wp, dataRoot: root };
}

/**
 * Unwrap WDK for a workspace using the device key (DPAPI / plain file).
 * Does not open SQLCipher catalog — keys only (safe under Electron ABI).
 */
export function unwrapWorkspaceWdk(workspaceId, env = process.env) {
  const root = dataRoot(env);
  const dp = devicePaths(root);
  fs.mkdirSync(dp.keysDir, { recursive: true, mode: 0o700 });
  const deviceKey = loadOrCreateDeviceKey(dp.deviceWrapped, env);
  const wp = workspacePaths(root, workspaceId);
  if (!fs.existsSync(wp.wdkWrapped)) {
    const err = new Error(`wdk.wrapped missing for workspace ${workspaceId}`);
    err.code = "WDK_MISSING";
    throw err;
  }
  const wdk = unwrapWdk(deviceKey, fs.readFileSync(wp.wdkWrapped));
  return { workspaceId, dataRoot: root, wdk };
}

/**
 * Build Core child-process env from an already-unwrapped WDK.
 */
export function brokerCoreEnvFromWdk(wdk, opts = {}) {
  const dataRootPath = opts.dataRoot || dataRoot(opts.baseEnv || process.env);
  return {
    env: mergeCoreLaunchEnv(opts.baseEnv || process.env, wdk, {
      dataRoot: dataRootPath,
      localFirst: opts.localFirst,
      externalMint: opts.externalMint,
    }),
    keys: buildCoreKeyEnv(wdk),
    dataRoot: dataRootPath,
  };
}

/**
 * Full broker path: device key → unwrap WDK → Core launch env.
 * WDK is zeroized from the return value (only derived keys + env).
 */
export function brokerCoreEnvFromWorkspace(workspaceId, opts = {}) {
  const envIn = opts.env || process.env;
  const { dataRoot: root, wdk } = unwrapWorkspaceWdk(workspaceId, envIn);
  try {
    const launched = brokerCoreEnvFromWdk(wdk, {
      dataRoot: root,
      localFirst: opts.localFirst,
      externalMint: opts.externalMint,
      baseEnv: opts.baseEnv || envIn,
    });
    if (launched.env.SHINRAI_WDK || launched.env.SHINRAI_WDK_HEX) {
      throw new Error("broker leaked WDK into Core env");
    }
    return {
      workspaceId,
      dataRoot: launched.dataRoot,
      env: launched.env,
      keys: launched.keys,
    };
  } finally {
    wdk.fill(0);
  }
}

/**
 * Open workspace (catalog) + broker Core env. Avoid in Electron main when
 * better-sqlite3 ABI ≠ Electron NODE_MODULE_VERSION — use seedWorkspaceForBroker.
 */
export function openWorkspaceAndBrokerCore(workspaceId, opts = {}) {
  const envIn = opts.env || process.env;
  const ws = openWorkspace(workspaceId, envIn);
  const brokered = brokerCoreEnvFromWdk(ws.wdk, {
    dataRoot: dataRoot(envIn),
    localFirst: opts.localFirst,
    externalMint: opts.externalMint,
    baseEnv: opts.baseEnv || envIn,
  });
  return { workspace: ws, ...brokered };
}
