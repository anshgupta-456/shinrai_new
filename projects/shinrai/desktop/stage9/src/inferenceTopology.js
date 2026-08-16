/**
 * Binding inference topology — desktop vs Spark (stateless compute).
 * Machine-readable twin of projects/spark/config/inference-topology.json.
 *
 * LOCAL owns state + broker + 8 MCP tools.
 * SERVER owns genius/embed/rerank + product OCR + ASR/vision compute.
 * Laptop must not host required OCR/LLM/embed weights.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { SERVER_IDS } from "./servers.js";
import { REMOTE_SERVER_IDS } from "./remoteServers.js";

const here = path.dirname(fileURLToPath(import.meta.url));

export const LOCAL_MCP_IDS = SERVER_IDS.slice();

export const FORBIDDEN_LOCAL_SERVICES = Object.freeze([
  "genius",
  "embed-server",
  "rerank-server",
  "unlimited-ocr",
  "paddle-ocr",
  "odl-jvm",
  "asr-server",
  "spark-gateway",
]);

export const SERVER_B1_ALIASES = Object.freeze(["embed", "rerank", "genius"]);

export const PRODUCT_OCR_ENV = "SIL_PRODUCT_OCR_URL";
export const ASR_ENV = "SHINRAI_ASR_URL";
export const SPARK_URL_ENV = "SHINRAI_SPARK_URL";

/**
 * WS / laptop host-side Unlimited-OCR publish (compose 9011→9010).
 * Prefer projects/spark/config/inference-topology.json product_ocr.default_url (:9011).
 * Container DNS: shinrai-unlimited-ocr:9010. Bare H200 may bind host :9010 — set env explicitly.
 */
export const PRODUCT_OCR_HOST_DEFAULT = "http://127.0.0.1:9011/v1/parse";
export const PRODUCT_OCR_CONTAINER_DEFAULT = "http://shinrai-unlimited-ocr:9010/v1/parse";

/**
 * Load the Spark-side topology JSON (authoritative for residency + OCR policy).
 */
export function loadServerTopology(explicitPath) {
  const candidates = [
    explicitPath,
    process.env.SHINRAI_INFERENCE_TOPOLOGY,
    path.resolve(here, "../../../../spark/config/inference-topology.json"),
    path.resolve(here, "../../../../../spark/config/inference-topology.json"),
  ].filter(Boolean);

  for (const p of candidates) {
    try {
      if (fs.existsSync(p)) {
        return { path: p, topology: JSON.parse(fs.readFileSync(p, "utf8")) };
      }
    } catch {
      /* try next */
    }
  }
  return { path: null, topology: null };
}

/**
 * Assert laptop plane does not claim required inference services.
 * @returns {{ ok: boolean, violations: string[] }}
 */
export function assertLocalPlaneClean(env = process.env) {
  const violations = [];
  // Primary path must go through Spark / product OCR URLs — local weights flags are opt-in offline only.
  if (env.SHINRAI_FORCE_LOCAL_GENIUS === "1") {
    violations.push("SHINRAI_FORCE_LOCAL_GENIUS forbidden on binding local-first path");
  }
  if (env.SHINRAI_FORCE_LOCAL_OCR === "1") {
    violations.push("SHINRAI_FORCE_LOCAL_OCR forbidden — product OCR is server Unlimited-OCR");
  }
  if (env.SHINRAI_FORCE_LOCAL_EMBED === "1") {
    violations.push("SHINRAI_FORCE_LOCAL_EMBED forbidden — embed is Spark alias embed");
  }
  return { ok: violations.length === 0, violations };
}

/**
 * Classify a service id into local | remote | unknown.
 */
export function classifyService(id) {
  if (LOCAL_MCP_IDS.includes(id)) return "local";
  if (REMOTE_SERVER_IDS.includes(id)) return "remote";
  return "unknown";
}

/**
 * Snapshot used by gates and ops.
 */
export function topologySnapshot() {
  const loaded = loadServerTopology();
  const localClean = assertLocalPlaneClean();
  return {
    authority: "desktop-runtime + spark-stateless-compute + B1",
    local_mcp: LOCAL_MCP_IDS,
    remote_mcp: REMOTE_SERVER_IDS.slice(),
    server_b1_aliases: SERVER_B1_ALIASES.slice(),
    product_ocr_env: PRODUCT_OCR_ENV,
    asr_env: ASR_ENV,
    spark_url_env: SPARK_URL_ENV,
    local_plane_clean: localClean.ok,
    local_violations: localClean.violations,
    server_topology_path: loaded.path,
    server_max_llm_residents: loaded.topology?.server?.b1_pinned?.max_llm_residents ?? null,
    product_ocr_not_spark_v1: loaded.topology?.server?.product_ocr?.not ?? null,
  };
}
