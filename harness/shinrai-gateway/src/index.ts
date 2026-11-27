/**
 * `shinrai-gateway` — serves SHINRAI Core's agent-run HTTP contract over
 * harness agents. Mount it beside the agent spine and a local model adapter;
 * see `shinrai-runtime.cordis.yml` in this package for the deploy composition.
 *
 * Secrets never live in cordis.yml: the Bearer key Core uses and the read
 * channel's service key are read from the environment variables named here.
 *
 * @module @shristyverse/snh-shinrai-gateway
 */

import { tmpdir } from 'node:os'
import type { Context } from '@shristyverse/cordis'
import Schema from '@shristyverse/schemastery'
import { ShinraiGateway } from './gateway.ts'
import type { ShinraiProduct } from './read-channel.ts'

export * from './attachments.ts'
export * from './gateway.ts'
export * from './history.ts'
export * from './read-channel.ts'
export * from './tools.ts'

export const name = 'shinrai-gateway'
export const inject = ['agents', 'tools', 'systemPrompt']

/** Deployment config. Every secret is named by environment variable, never inlined. */
export interface Config {
  host: string
  port: number
  product: ShinraiProduct
  provider: string
  model: string
  maxTokens?: number
  apiKeyEnv: string
  serviceKeyEnv: string
  coreReadUrl: string
  readTimeoutMs: number
  maxRunMs: number
  keepFinishedRunsMs: number
  maxBodyBytes: number
  maxConcurrentRuns: number
  timeZone?: string
  clarifyTimeoutMs: number
  contextWindow: number
  maxImages: number
  maxImageBytes: number
  maxImageDimension: number
  cwd?: string
}

export const Config: Schema<Config> = Schema.object({
  host: Schema.string().default('127.0.0.1'),
  port: Schema.natural().default(8811),
  // One gateway process serves one product: Corporate or Factory (each its own process, port and key). Education is
  // not served: its grading and exam tools are not ported yet.
  product: Schema.union(['corporate', 'factory']).default('corporate'),
  provider: Schema.string().default('shinrai-local'),
  model: Schema.string().required(),
  maxTokens: Schema.natural(),
  apiKeyEnv: Schema.string().default('SHINRAI_GATEWAY_API_KEY'),
  serviceKeyEnv: Schema.string().default('SHINRAI_RUNTIME_SERVICE_KEY'),
  coreReadUrl: Schema.string().default('http://127.0.0.1:13011/internal/read'),
  readTimeoutMs: Schema.natural().default(20_000),
  maxRunMs: Schema.natural().default(600_000),
  keepFinishedRunsMs: Schema.natural().default(300_000),
  maxBodyBytes: Schema.natural().default(16 * 1024 * 1024),
  // The model behind one gateway serves few requests at a time; more runs than this only queue and time out.
  maxConcurrentRuns: Schema.natural().default(8),
  // IANA zone for the date and time the model is told; the process zone when unset.
  timeZone: Schema.string(),
  clarifyTimeoutMs: Schema.natural().default(300_000),
  // The model's window in tokens. The deploy script reads it from the model server; this default is the
  // smallest window SHINRAI's model plane has served.
  contextWindow: Schema.natural().default(32_768),
  // Page pictures Core attaches for scanned documents. 0 for a model that cannot read images. The size and
  // edge limits sit above what Core sends (JPEG, longest edge 1024, at most 350 KB a page).
  maxImages: Schema.natural().default(6),
  maxImageBytes: Schema.natural().default(1024 * 1024),
  maxImageDimension: Schema.natural().default(2048),
  cwd: Schema.string(),
}) as Schema<Config>

/**
 * Start the gateway; disposal cancels live runs, disposes their agents and closes the port.
 * @throws when the API key environment variable is missing or shorter than 32 characters.
 */
export async function apply(ctx: Context, config: Config): Promise<void> {
  const apiKey = process.env[config.apiKeyEnv] ?? ''
  if (apiKey.length < 32) {
    throw new Error(`shinrai-gateway: environment variable ${config.apiKeyEnv} must hold the runtime key (at least 32 characters)`)
  }
  const gateway = new ShinraiGateway(ctx, {
    host: config.host,
    port: config.port,
    apiKey,
    product: config.product,
    provider: config.provider,
    model: config.model,
    ...(config.maxTokens === undefined ? {} : { maxTokens: config.maxTokens }),
    coreReadUrl: config.coreReadUrl,
    // A missing service key is not fatal at start: every read tool then fails closed with a clear message.
    serviceKey: process.env[config.serviceKeyEnv] ?? '',
    readTimeoutMs: config.readTimeoutMs,
    maxRunMs: config.maxRunMs,
    cwd: config.cwd ?? tmpdir(),
    keepFinishedRunsMs: config.keepFinishedRunsMs,
    maxBodyBytes: config.maxBodyBytes,
    maxConcurrentRuns: config.maxConcurrentRuns,
    ...(config.timeZone === undefined || config.timeZone === '' ? {} : { timeZone: config.timeZone }),
    clarifyTimeoutMs: config.clarifyTimeoutMs,
    contextWindow: config.contextWindow,
    maxImages: config.maxImages,
    maxImageBytes: config.maxImageBytes,
    maxImageDimension: config.maxImageDimension,
  })
  const port = await gateway.start()
  process.stderr.write(`[shinrai-gateway] ${config.product} runtime listening on ${config.host}:${port}\n`)
  ctx.effect(() => () => gateway.close(), 'shinrai-gateway.serve')
}
