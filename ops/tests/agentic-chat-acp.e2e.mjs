/**
 * Optional real-runtime E2E for an ACP-backed bounded review mesh.
 *
 * It creates a Docker *internal* network, starts an OpenAI-compatible mock
 * bridge on that network, and drives two read-only reviewers plus a primary
 * reconciliation through real `grok agent … stdio` ACP sessions. No external
 * route, credential, or model endpoint is involved.
 *
 * Run after building the pinned Shinrai Design Grok Build runtime image:
 *   SHINRAI_GROK_E2E_IMAGE=shinrai-grok-build:<platform-sha> \
 *     node --test ops/tests/agentic-chat-acp.e2e.mjs
 */
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { basename, dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import test from "node:test";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const { executeBoundedReview, loadProductAgentProfiles } = await import(
  pathToFileURL(resolve(root, "ops", "agentic-chat-profiles.mjs")).href,
);
const image = process.env.SHINRAI_GROK_E2E_IMAGE;
const EXPECTED_ROUTE_INVENTORY = Object.freeze({
  corporate: Object.freeze([
    "compose-workspace",
    "draft-communications",
    "ground-knowledge",
    "memory-consolidate",
    "prepare-meetings",
  ]),
  education: Object.freeze([
    "author-exams",
    "compose-workspace",
    "ground-knowledge",
    "memory-consolidate",
    "review-grading",
  ]),
  factory: Object.freeze([
    "author-cad-request",
    "compose-workspace",
    "coordinate-work",
    "memory-consolidate",
    "reconstruct-drawing",
    "review-engineering",
  ]),
});

const MOCK_MODEL_SERVER = String.raw`const http=require("node:http");
http.createServer((req,res)=>{let body="";req.on("data",c=>body+=c);req.on("end",()=>{
  let payload={};try{payload=JSON.parse(body||"{}")}catch{}
  console.log(JSON.stringify({method:req.method,url:req.url,model:payload.model,stream:payload.stream===true}));
  if(req.method!=="POST"||req.url!=="/v1/chat/completions"){
    res.writeHead(400,{"content-type":"application/json"});return res.end(JSON.stringify({error:"unexpected local model request"}));
  }
  const created=Math.floor(Date.now()/1000);
  const content="Evidence review complete: source-backed and non-authorizing.";
  const model=typeof payload.model==="string"?payload.model:"shinrai-genius";
  const chunk=(delta,finish_reason)=>({id:"chatcmpl-shinrai-e2e",object:"chat.completion.chunk",created,model,choices:[{index:0,delta,finish_reason}]});
  if(payload.stream){
    res.writeHead(200,{"content-type":"text/event-stream","cache-control":"no-cache"});
    // Match Grok Build's own OpenAI-compatible test server: the terminal
    // finish reason accompanies the final content chunk, followed by [DONE].
    res.write("data: "+JSON.stringify(chunk({role:"assistant",content},"stop"))+"\n\n");
    res.write("data: "+JSON.stringify({id:"chatcmpl-shinrai-e2e",object:"chat.completion.chunk",created,model,choices:[],usage:{prompt_tokens:10,completion_tokens:8,total_tokens:18}})+"\n\n");
    return res.end("data: [DONE]\n\n");
  }
  res.writeHead(200,{"content-type":"application/json"});
  return res.end(JSON.stringify({id:"chatcmpl-shinrai-e2e",object:"chat.completion",created,model,choices:[{index:0,message:{role:"assistant",content},finish_reason:"stop"}],usage:{prompt_tokens:1,completion_tokens:1,total_tokens:2}}));
});}).listen(8080,"0.0.0.0");`;

function docker(args, { input } = {}) {
  return new Promise((resolvePromise, reject) => {
    const child = spawn("docker", args, { stdio: [input ? "pipe" : "ignore", "pipe", "pipe"] });
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (chunk) => { stdout += chunk; });
    child.stderr.on("data", (chunk) => { stderr += chunk; });
    child.on("error", reject);
    child.on("close", (code) => {
      if (code === 0) resolvePromise(stdout.trim());
      else reject(new Error(`docker ${args.join(" ")} failed (${code}): ${stderr.trim()}`));
    });
    if (input) child.stdin.end(input);
  });
}

async function removeQuietly(args) {
  try {
    await docker(args);
  } catch {
    // Test cleanup is best-effort; the original assertion remains the failure.
  }
}

function runAcpTurn({ network, invocation }) {
  const definitionName = basename(invocation.agent_definition);
  const command = [
    "set -eu",
    "mkdir -p /tmp/grok",
    "cp /shinrai-e2e/grok-build-e2e-config.toml /tmp/grok/config.toml",
    `cp /shinrai-design/agents/${definitionName} /tmp/grok/agent.md`,
    "GROK_HOME=/tmp/grok GROK_TELEMETRY_ENABLED=false GROK_FEEDBACK_ENABLED=false exec grok agent --model shinrai-genius stdio",
  ].join("; ");
  return new Promise((resolvePromise, reject) => {
    const child = spawn("docker", [
      "run", "--rm", "--network", network, "-i",
      "--volume", `${join(root, "platforms", "shinrai-design")}:/shinrai-design:ro`,
      "--volume", `${join(root, "ops", "tests", "fixtures")}:/shinrai-e2e:ro`,
      "--entrypoint", "sh", image, "-lc", command,
    ], { stdio: ["pipe", "pipe", "pipe"] });
    let buffer = "";
    let stderr = "";
    let report = "";
    const transcript = [];
    let finished = false;
    const send = (id, method, params) => child.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", id, method, params })}\n`);
    const finish = (error, result) => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      child.stdin.end();
      child.kill("SIGTERM");
      if (error) reject(error);
      else resolvePromise(result);
    };
    child.stdout.on("data", (chunk) => {
      buffer += chunk;
      for (;;) {
        const end = buffer.indexOf("\n");
        if (end < 0) break;
        const line = buffer.slice(0, end);
        buffer = buffer.slice(end + 1);
        let message;
        try {
          message = JSON.parse(line);
        } catch {
          continue;
        }
        transcript.push({
          id: message.id,
          method: message.method,
          stopReason: message.result?.stopReason,
          error: message.error?.message,
          update: message.params?.update?.sessionUpdate,
          content: String(message.params?.update?.content?.text ?? "").slice(0, 240),
          updateData: JSON.stringify(message.params?.update ?? {}).slice(0, 800),
        });
        if (message.id === 1) {
          send(2, "session/new", { cwd: "/tmp", mcpServers: [] });
        } else if (message.id === 2) {
          const sessionId = message.result?.sessionId;
          if (typeof sessionId !== "string" || !sessionId) {
            finish(new Error("ACP session/new omitted sessionId"));
            return;
          }
          // Mirror Shinrai Design's ACP adapter: the advertised local-model ID is
          // selected explicitly for every new session before a prompt can run.
          // This prevents the upstream Grok default alias from escaping the
          // SHINRAI-local model boundary.
          child.__shinraiSessionId = sessionId;
          send(3, "session/set_model", { sessionId, modelId: "shinrai-genius" });
        } else if (message.id === 3) {
          const sessionId = child.__shinraiSessionId;
          if (message.error || typeof sessionId !== "string") {
            finish(new Error(`ACP model selection failed: ${JSON.stringify(message)}`));
            return;
          }
          const prompt = [
            `Role: ${invocation.agent_id}`,
            `Phase: ${invocation.phase}`,
            `Required task: ${invocation.task_id}`,
            `Required skill: ${invocation.skill_id}`,
            `Skill digest: ${invocation.skill_sha256}`,
            `Skill instructions:\n${invocation.skill_instructions}`,
            `Evidence: ${JSON.stringify(invocation.input)}`,
            `Review reports: ${JSON.stringify(invocation.review_reports ?? [])}`,
          ].join("\n");
          send(4, "session/prompt", { sessionId, prompt: [{ type: "text", text: prompt }] });
        } else if (message.method === "session/update" && message.params?.update?.sessionUpdate === "agent_message_chunk") {
          report += String(message.params.update.content?.text ?? "");
        } else if (message.id === 4) {
          if (message.result?.stopReason !== "end_turn") {
            finish(new Error(`ACP prompt failed: ${JSON.stringify(message)}`));
            return;
          }
          if (/unrecognized key/u.test(stderr)) {
            finish(new Error(`Grok config warning: ${stderr}`));
            return;
          }
          finish(null, { report });
        }
      }
    });
    child.stderr.on("data", (chunk) => { stderr += chunk; });
    child.on("error", (error) => finish(error));
    child.on("close", (code) => {
      if (!finished) finish(new Error(stderr || `ACP child exited before completing (${code})`));
    });
    const timer = setTimeout(
      () => {
        const samplerLog = stderr
          .split("\n")
          .filter((line) => /response|stream|sampling|empty|retry/i.test(line))
          .slice(-40)
          .join("\n");
        finish(new Error(`${samplerLog || "ACP prompt timed out"}\nACP: ${JSON.stringify(transcript)}`));
      },
      30_000,
    );
    send(1, "initialize", {
      protocolVersion: 1,
      clientCapabilities: { terminal: false },
      clientInfo: { name: "shinrai-agentic-mesh-e2e", version: "1" },
    });
  });
}

test("real Grok ACP sessions execute every Shinrai Design edition mesh over an internal-only bridge", {
  skip: image ? false : "set SHINRAI_GROK_E2E_IMAGE to the built Shinrai Design Grok Build runtime image",
}, async () => {
  const network = `shinrai-agentic-e2e-${process.pid}-${Date.now()}`;
  let mockId = null;
  try {
    await docker(["network", "create", "--internal", network]);
    const networkInfo = JSON.parse(await docker(["network", "inspect", network]));
    assert.equal(networkInfo[0]?.Internal, true);
    mockId = await docker([
      "run", "-d", "--rm", "--network", network, "--network-alias", "shinrai-genius-e2e",
      "--entrypoint", "node", image, "-e", MOCK_MODEL_SERVER,
    ]);

    const profiles = loadProductAgentProfiles(root);
    let taskCount = 0;
    const routeInventory = {};
    for (const { product, profile } of profiles) {
      routeInventory[product] = profile.skills.task_routes
        .map((route) => route.task)
        .sort();
      for (const route of profile.skills.task_routes) {
        taskCount += 1;
        const calls = [];
        const result = await executeBoundedReview({
          profile,
          input: {
            task_id: route.task,
            source_pages: 3,
            evidence_conflict: true,
            proposed_geometry: true,
            proposed_action: true,
            sensitive_data: true,
            assessment: true,
          },
          runAgent: async (invocation) => {
            calls.push({
              phase: invocation.phase,
              agent_id: invocation.agent_id,
              can_write: invocation.can_write,
              task_id: invocation.task_id,
              skill_path: invocation.skill_path,
            });
            return runAcpTurn({ network, invocation });
          },
        });

        assert.deepEqual(
          calls.filter((call) => call.phase === "review").map((call) => call.agent_id),
          profile.orchestration.reviewers.map((reviewer) => reviewer.id),
          `${product}/${route.task} reviewer order`,
        );
        assert.deepEqual(calls.at(-1), {
          phase: "reconcile",
          agent_id: profile.orchestration.primary_id,
          can_write: true,
          task_id: route.task,
          skill_path: route.skill,
        });
        assert.ok(calls.every((call) => call.task_id === route.task && call.skill_path === route.skill));
        assert.equal(result.reviewers.length, 2);
        assert.match(result.reconciliation, /Evidence review complete/u);
      }
    }

    const requests = (await docker(["logs", mockId]))
      .split("\n")
      .filter(Boolean)
      .map((line) => JSON.parse(line));
    assert.deepEqual(routeInventory, EXPECTED_ROUTE_INVENTORY);
    assert.equal(
      taskCount,
      Object.values(EXPECTED_ROUTE_INVENTORY).reduce((sum, routes) => sum + routes.length, 0),
    );
    assert.ok(requests.length >= taskCount * 3);
    assert.ok(requests.every((request) => request.method === "POST" && request.url === "/v1/chat/completions"));
    assert.ok(
      requests.every((request) => request.model === "shinrai-genius"),
      `unexpected local model aliases: ${JSON.stringify(requests.map((request) => request.model))}`,
    );
  } catch (error) {
    const mockLog = mockId ? await docker(["logs", mockId]).catch(() => "<unavailable>") : "<not started>";
    throw new Error(`${error instanceof Error ? error.message : String(error)}\nMock: ${mockLog}`);
  } finally {
    if (mockId) await removeQuietly(["rm", "-f", mockId]);
    await removeQuietly(["network", "rm", network]);
  }
});
