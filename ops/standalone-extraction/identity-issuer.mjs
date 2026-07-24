#!/usr/bin/env node
import { createHash } from "node:crypto";
import { mkdir, open, readFile, rename } from "node:fs/promises";
import { dirname } from "node:path";
import { PrimaryIdentityStore } from "../../projects/Shinrai-Design/src/primary-identity.mjs";

const PRODUCTS = new Set(["corporate", "education", "factory"]);
const product = process.env.SHINRAI_EXTRACTION_PRODUCT;
if (!PRODUCTS.has(product)) throw new Error("standalone extraction product is invalid");

const identityDb = process.env.SHINRAI_EXTRACTION_IDENTITY_DB;
const handoff = process.env.SHINRAI_EXTRACTION_HANDOFF;
const privateKeyFile = process.env.SHINRAI_EXTRACTION_SIGNING_PRIVATE_KEY_FILE;
const passwordFile = process.env.SHINRAI_EXTRACTION_OPERATOR_PASSWORD_FILE;
if (![identityDb, handoff, privateKeyFile, passwordFile].every((value) => typeof value === "string" && value.startsWith("/"))) {
  throw new Error("standalone extraction identity paths must be absolute");
}

const [signingKey, password] = await Promise.all([
  readFile(privateKeyFile, "utf8"),
  readFile(passwordFile, "utf8"),
]);
if (Buffer.byteLength(password, "utf8") < 32) throw new Error("standalone extraction password secret is too short");

const identity = new PrimaryIdentityStore({ path: identityDb, signingKey });
const tenant = `extraction-${product}`;
const user = `operator-${product}`;
const email = `${product}@standalone.invalid`;
identity.createTenant({ id: tenant, displayName: `SHINRAI ${product} extraction` });
identity.createUser({ id: user, email, displayName: "Standalone Operator", password });
identity.grantMembership({ actorId: user, userId: user, tenantId: tenant, product, role: "operator" });
const authenticated = identity.authenticate(email, password);
if (authenticated.memberships.length !== 1 || authenticated.memberships[0].product !== product) {
  throw new Error("standalone identity admitted a sibling membership");
}
const session = identity.createSession(authenticated, {
  deviceId: `extraction-${product}`,
  idleSeconds: 600,
  absoluteSeconds: 600,
});
const assertion = identity.mintProductAssertion(session.token, product);
const verified = identity.verifyProductAssertion(assertion, product);
if (verified.product !== product || verified.tenant !== tenant || !identity.verifyAuditChain()) {
  throw new Error("standalone identity assertion verification failed");
}
identity.close();

await mkdir(dirname(handoff), { recursive: true, mode: 0o700 });
const temporary = `${handoff}.tmp-${process.pid}`;
const handle = await open(temporary, "wx", 0o600);
try {
  await handle.writeFile(assertion, "utf8");
  await handle.sync();
} finally {
  await handle.close();
}
await rename(temporary, handoff);
console.log(JSON.stringify({
  schema: "shinrai.standalone-identity-receipt.v1",
  product,
  tenant,
  assertion_sha256: createHash("sha256").update(assertion).digest("hex"),
  memberships: 1,
  audit_chain_valid: true,
}));
