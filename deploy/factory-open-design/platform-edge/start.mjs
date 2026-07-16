import { closeSync, constants, fstatSync, lstatSync, openSync, readFileSync } from "node:fs";
import { createFactoryPlatformEdge } from "./server.mjs";

function required(name) {
  const value = String(process.env[name] ?? "").trim();
  if (!value) throw new Error(`${name} is required`);
  return value;
}

function regularFile(name, { secret = false } = {}) {
  const path = required(name);
  const info = lstatSync(path);
  if (!info.isFile() || info.isSymbolicLink()) throw new Error(`${name} must reference a regular non-symlink file`);
  if (secret && (info.mode & 0o077)) throw new Error(`${name} file permissions must be 0600`);
  if (info.size < 1 || info.size > 16 * 1024) throw new Error(`${name} file size is invalid`);
  const descriptor = openSync(path, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
  try {
    const current = fstatSync(descriptor);
    if (current.dev !== info.dev || current.ino !== info.ino || !current.isFile()) throw new Error(`${name} changed while opening`);
    return readFileSync(descriptor, "utf8").trim();
  } finally {
    closeSync(descriptor);
  }
}

const server = createFactoryPlatformEdge({
  publicKey: regularFile("FACTORY_PLATFORM_ASSERTION_PUBLIC_KEY_FILE"),
  bridgeToken: regularFile("FACTORY_PLATFORM_CAD_BRIDGE_TOKEN_FILE", { secret: true }),
  reauthUrl: required("FACTORY_PLATFORM_RECONFIRM_URL"),
  cadBridgeUrl: required("FACTORY_PLATFORM_CAD_BRIDGE_URL"),
  approvalListUrl: required("FACTORY_PLATFORM_APPROVAL_LIST_URL"),
  allowedOrigin: required("FACTORY_PLATFORM_ORIGIN").replace(/\/$/u, ""),
});

server.listen(Number.parseInt(process.env.FACTORY_PLATFORM_EDGE_PORT ?? "7462", 10), process.env.FACTORY_PLATFORM_EDGE_BIND_HOST ?? "0.0.0.0");
