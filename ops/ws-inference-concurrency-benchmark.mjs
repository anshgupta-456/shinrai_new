#!/usr/bin/env node

import { createHash } from "node:crypto";
import { execFile } from "node:child_process";
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, isAbsolute, resolve } from "node:path";
import { promisify } from "node:util";
import { performance } from "node:perf_hooks";
import { pathToFileURL } from "node:url";

const execFileAsync = promisify(execFile);

const invariant = (condition, message) => {
  if (!condition) throw new Error(message);
};

const parseInteger = (name, value, minimum, maximum) => {
  invariant(/^\d+$/u.test(String(value)), `${name} must be an integer`);
  const parsed = Number(value);
  invariant(parsed >= minimum && parsed <= maximum, `${name} is outside its admitted range`);
  return parsed;
};

const parseArgs = (argv) => {
  const values = {};
  for (let index = 0; index < argv.length; index += 2) {
    const key = argv[index];
    const value = argv[index + 1];
    invariant(key?.startsWith("--") && value !== undefined, `invalid argument near ${key ?? "<end>"}`);
    invariant(values[key] === undefined, `duplicate argument: ${key}`);
    values[key] = value;
  }
  const endpoint = values["--endpoint"] ?? "http://127.0.0.1:8003/v1/chat/completions";
  const parsedEndpoint = new URL(endpoint);
  invariant(
    parsedEndpoint.protocol === "http:" &&
      (parsedEndpoint.hostname === "127.0.0.1" || parsedEndpoint.hostname === "localhost"),
    "benchmark endpoint must be loopback HTTP",
  );
  const output = values["--output"];
  invariant(output && isAbsolute(output), "--output must be an absolute path");
  return {
    engine: values["--engine"] ?? "unknown",
    profile: values["--profile"] ?? "unspecified",
    endpoint: parsedEndpoint.href,
    model: values["--model"] ?? "shinrai-genius",
    clients: parseInteger("clients", values["--clients"] ?? "20", 1, 100),
    repetitions: parseInteger("repetitions", values["--repetitions"] ?? "3", 1, 10),
    warmups: parseInteger("warmups", values["--warmups"] ?? "2", 0, 20),
    maxTokens: parseInteger("max tokens", values["--max-tokens"] ?? "128", 16, 2048),
    timeoutMs: parseInteger("timeout ms", values["--timeout-ms"] ?? "180000", 1000, 900000),
    promptChars: parseInteger("prompt chars", values["--prompt-chars"] ?? "4096", 512, 32768),
    gpuSampleMs: parseInteger("GPU sample ms", values["--gpu-sample-ms"] ?? "250", 100, 5000),
    output: resolve(output),
  };
};

export const percentile = (values, percentileValue) => {
  invariant(values.length > 0, "percentile requires values");
  const sorted = [...values].sort((left, right) => left - right);
  const index = Math.max(0, Math.ceil((percentileValue / 100) * sorted.length) - 1);
  return sorted[index];
};

const rounded = (value) => Math.round(value * 100) / 100;

const buildSyntheticPrompt = (clientId, targetChars) => {
  const seed =
    "SHINRAI synthetic appliance benchmark. No tenant data. " +
    "稼働状況、承認待ち、会議準備、採点確認、製造レビューを簡潔に整理します。 " +
    "Return a numbered bilingual operations briefing with concrete but fictional details. ";
  let prompt = "";
  while (prompt.length < targetChars) prompt += seed;
  return `${prompt.slice(0, targetChars)}\nSynthetic client: ${clientId}. Produce twelve numbered items.`;
};

export const parseSseStream = async (body, startedAt) => {
  invariant(body, "streaming response body is missing");
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let firstTokenAt = null;
  let tokenEvents = 0;
  let completionTokens = null;
  let promptTokens = null;
  let finishReason = null;

  const processLine = (line) => {
    if (!line.startsWith("data:")) return false;
    const data = line.slice(5).trim();
    if (!data || data === "[DONE]") return data === "[DONE]";
    const event = JSON.parse(data);
    if (event.usage) {
      completionTokens = Number.isInteger(event.usage.completion_tokens)
        ? event.usage.completion_tokens
        : completionTokens;
      promptTokens = Number.isInteger(event.usage.prompt_tokens) ? event.usage.prompt_tokens : promptTokens;
    }
    for (const choice of event.choices ?? []) {
      const delta = choice.delta ?? {};
      const hasToken =
        (typeof delta.content === "string" && delta.content.length > 0) ||
        (typeof delta.reasoning_content === "string" && delta.reasoning_content.length > 0) ||
        (typeof delta.reasoning === "string" && delta.reasoning.length > 0) ||
        (Array.isArray(delta.tool_calls) && delta.tool_calls.length > 0);
      if (hasToken) {
        firstTokenAt ??= performance.now();
        tokenEvents += 1;
      }
      finishReason = choice.finish_reason ?? finishReason;
    }
    return false;
  };

  let done = false;
  while (!done) {
    const chunk = await reader.read();
    buffer += decoder.decode(chunk.value ?? new Uint8Array(), { stream: !chunk.done });
    const lines = buffer.split(/\r?\n/u);
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      if (processLine(line)) {
        done = true;
        break;
      }
    }
    if (chunk.done) {
      if (buffer) processLine(buffer);
      break;
    }
  }
  const endedAt = performance.now();
  invariant(firstTokenAt !== null, "stream completed without a token event");
  const outputTokens = completionTokens ?? tokenEvents;
  invariant(outputTokens > 0, "stream reported no completion tokens");
  return {
    ttft_ms: rounded(firstTokenAt - startedAt),
    e2e_ms: rounded(endedAt - startedAt),
    output_tokens: outputTokens,
    prompt_tokens: promptTokens,
    token_events: tokenEvents,
    mean_itl_ms: outputTokens > 1 ? rounded((endedAt - firstTokenAt) / (outputTokens - 1)) : 0,
    finish_reason: finishReason,
  };
};

const classifyError = (error) => {
  if (error?.name === "AbortError") return "request_timeout";
  if (typeof error?.message === "string" && /^HTTP \d{3}$/u.test(error.message)) return error.message.replace(" ", "_");
  return "request_failed";
};

const runRequest = async (config, clientId, repetition) => {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), config.timeoutMs);
  const startedAt = performance.now();
  try {
    const response = await fetch(config.endpoint, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        model: config.model,
        messages: [
          {
            role: "system",
            content: "You are a concise bilingual operations assistant. This is synthetic benchmark data.",
          },
          { role: "user", content: buildSyntheticPrompt(`${repetition}-${clientId}`, config.promptChars) },
        ],
        stream: true,
        stream_options: { include_usage: true },
        max_tokens: config.maxTokens,
        temperature: 0,
        reasoning_effort: "none",
      }),
      signal: controller.signal,
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return {
      client_id: clientId,
      repetition,
      ok: true,
      ...(await parseSseStream(response.body, startedAt)),
    };
  } catch (error) {
    return {
      client_id: clientId,
      repetition,
      ok: false,
      error_class: classifyError(error),
      e2e_ms: rounded(performance.now() - startedAt),
    };
  } finally {
    clearTimeout(timer);
  }
};

const readGpu = async () => {
  const { stdout } = await execFileAsync("nvidia-smi", [
    "--query-gpu=memory.used,memory.total,utilization.gpu",
    "--format=csv,noheader,nounits",
  ]);
  const [used, total, utilization] = stdout.trim().split(",").map((value) => Number(value.trim()));
  invariant([used, total, utilization].every(Number.isFinite), "invalid nvidia-smi sample");
  return { used_mib: used, total_mib: total, utilization_percent: utilization };
};

const sampleGpu = async (intervalMs, stopSignal) => {
  const samples = [];
  while (!stopSignal.stopped) {
    try {
      samples.push({ at_ms: Date.now(), ...(await readGpu()) });
    } catch {
      samples.push({ at_ms: Date.now(), sample_error: true });
    }
    if (!stopSignal.stopped) await new Promise((resolveDelay) => setTimeout(resolveDelay, intervalMs));
  }
  return samples;
};

export const summarizeResults = (results, wallMs, gpuSamples) => {
  const successful = results.filter((result) => result.ok);
  const failed = results.filter((result) => !result.ok);
  const totalOutputTokens = successful.reduce((sum, result) => sum + result.output_tokens, 0);
  const usableGpuSamples = gpuSamples.filter((sample) => Number.isFinite(sample.used_mib));
  const errorClasses = {};
  for (const result of failed) errorClasses[result.error_class] = (errorClasses[result.error_class] ?? 0) + 1;
  const metrics = (key) =>
    successful.length > 0
      ? {
          p50: rounded(percentile(successful.map((result) => result[key]), 50)),
          p95: rounded(percentile(successful.map((result) => result[key]), 95)),
          max: rounded(Math.max(...successful.map((result) => result[key]))),
        }
      : null;
  return {
    requests: {
      attempted: results.length,
      succeeded: successful.length,
      failed: failed.length,
      success_rate: rounded(successful.length / results.length),
      error_classes: errorClasses,
    },
    latency_ms: {
      ttft: metrics("ttft_ms"),
      e2e: metrics("e2e_ms"),
      mean_itl: metrics("mean_itl_ms"),
    },
    throughput: {
      completion_tokens: totalOutputTokens,
      completion_tokens_per_second: wallMs > 0 ? rounded(totalOutputTokens / (wallMs / 1000)) : 0,
    },
    gpu: {
      sample_count: usableGpuSamples.length,
      baseline_used_mib: usableGpuSamples[0]?.used_mib ?? null,
      peak_used_mib:
        usableGpuSamples.length > 0 ? Math.max(...usableGpuSamples.map((sample) => sample.used_mib)) : null,
      peak_utilization_percent:
        usableGpuSamples.length > 0
          ? Math.max(...usableGpuSamples.map((sample) => sample.utilization_percent))
          : null,
    },
  };
};

const main = async () => {
  const config = parseArgs(process.argv.slice(2));
  const prompt = buildSyntheticPrompt("contract", config.promptChars);
  const healthUrl = new URL("/health", config.endpoint).href;
  const healthResponse = await fetch(healthUrl, { signal: AbortSignal.timeout(10_000) });
  invariant(healthResponse.ok, `model health failed with HTTP ${healthResponse.status}`);

  for (let warmup = 0; warmup < config.warmups; warmup += 1) {
    const result = await runRequest(config, warmup, -1);
    invariant(result.ok, `warmup ${warmup} failed: ${result.error_class}`);
  }

  const stopSignal = { stopped: false };
  const gpuPromise = sampleGpu(config.gpuSampleMs, stopSignal);
  const results = [];
  const benchmarkStartedAt = performance.now();
  for (let repetition = 0; repetition < config.repetitions; repetition += 1) {
    const wave = Array.from({ length: config.clients }, (_, clientId) =>
      runRequest(config, clientId, repetition),
    );
    results.push(...(await Promise.all(wave)));
  }
  const wallMs = performance.now() - benchmarkStartedAt;
  stopSignal.stopped = true;
  const gpuSamples = await gpuPromise;
  const summary = summarizeResults(results, wallMs, gpuSamples);
  const report = {
    schema: "shinrai.inference-concurrency-benchmark.v1",
    generated_at: new Date().toISOString(),
    engine: config.engine,
    profile: config.profile,
    endpoint: config.endpoint,
    model: config.model,
    workload: {
      clients: config.clients,
      repetitions: config.repetitions,
      warmups: config.warmups,
      max_tokens: config.maxTokens,
      prompt_chars: config.promptChars,
      prompt_sha256: `sha256:${createHash("sha256").update(prompt).digest("hex")}`,
      synthetic_only: true,
      response_content_retained: false,
      wall_ms: rounded(wallMs),
    },
    summary,
    results,
    gpu_samples: gpuSamples,
  };
  await mkdir(dirname(config.output), { recursive: true });
  await writeFile(config.output, `${JSON.stringify(report, null, 2)}\n`, { mode: 0o600, flag: "wx" });
  process.stdout.write(`${JSON.stringify({ output: config.output, ...summary })}\n`);
  if (summary.requests.succeeded !== summary.requests.attempted) process.exitCode = 2;
};

const invokedAsMain =
  process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href;
if (invokedAsMain) {
  main().catch((error) => {
    process.stderr.write(`[shinrai-inference-benchmark] ERROR: ${error.message}\n`);
    process.exitCode = 1;
  });
}
