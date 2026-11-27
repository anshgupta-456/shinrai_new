/**
 * The model behind SHINRAI has a small window, so the deploy composition keeps a
 * run inside it two ways: the harness's compaction engine, with its token meter
 * and tool-result pruner, shortens an oversized tool result before the model
 * reads it again, and the gateway replays only as much earlier conversation as
 * fits. These tests run the real plugins over a fake model and a fake Core.
 * The engine's summarising step is not exercised here.
 */
import { createServer } from 'node:http'
import type { IncomingMessage, Server, ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { Context } from '@shristyverse/cordis'
import * as Spine from '@shristyverse/snh-agent-spine-demo'
import BasicCompactionEngine from '@shristyverse/snh-compaction-basic'
import ToolResultPruner from '@shristyverse/snh-compaction-tool-result-pruner'
import * as LlmLocal from '@shristyverse/snh-llm-local'
import TokenMeter from '@shristyverse/snh-token-meter'
import { ShinraiGateway } from '../src/gateway.ts'

const API_KEY = 'a'.repeat(48)
const SERVICE_KEY = 's'.repeat(48)

type Chunk = Record<string, unknown>
interface ModelRequest { messages: { role: string; content: unknown }[]; tools?: unknown[] }

/** What the fake model answers: stream chunks, or an HTTP error body. */
type Answer = Chunk[] | { status: number; body: unknown }
let script: (request: ModelRequest) => Answer = () => []
const modelRequests: ModelRequest[] = []
let coreBody: Record<string, unknown> = { threads: [] }

function listen(handler: (req: IncomingMessage, res: ServerResponse) => void): Promise<{ server: Server; port: number }> {
  const server = createServer(handler)
  return new Promise(resolve => server.listen(0, '127.0.0.1', () => resolve({ server, port: (server.address() as AddressInfo).port })))
}

const text = (t: string): Chunk[] => [
  { choices: [{ index: 0, delta: { content: t }, finish_reason: 'stop' }] },
  { choices: [], usage: { prompt_tokens: 100, completion_tokens: 10, total_tokens: 110 } },
]
const toolCall = (name: string, args: unknown): Chunk[] => [
  { choices: [{ index: 0, delta: { tool_calls: [{ index: 0, id: 'call_1', type: 'function', function: { name, arguments: JSON.stringify(args) } }] } }] },
  { choices: [{ index: 0, delta: {}, finish_reason: 'tool_calls' }] },
]
const flat = (r: ModelRequest): string => r.messages.map(m => typeof m.content === 'string' ? m.content : JSON.stringify(m.content)).join('\n')

let model: Server
let core: Server
let ctx: Context
let gateway: ShinraiGateway
let base: string

beforeAll(async () => {
  const m = await listen((req, res) => {
    void (async () => {
      const parts: Buffer[] = []
      for await (const part of req) parts.push(part as Buffer)
      const request = JSON.parse(Buffer.concat(parts).toString('utf8')) as ModelRequest
      modelRequests.push(request)
      const answer = script(request)
      if (!Array.isArray(answer)) {
        res.writeHead(answer.status, { 'content-type': 'application/json' })
        res.end(JSON.stringify(answer.body))
        return
      }
      res.writeHead(200, { 'content-type': 'text/event-stream' })
      for (const chunk of answer) res.write(`data: ${JSON.stringify(chunk)}\n\n`)
      res.end('data: [DONE]\n\n')
    })()
  })
  model = m.server
  const c = await listen((_req, res) => {
    res.writeHead(200, { 'content-type': 'application/json' })
    res.end(JSON.stringify(coreBody))
  })
  core = c.server

  ctx = new Context()
  await ctx.plugin(Spine, {
    includeHarnessIdentity: false, includeRuntimeContext: false, workspaceContext: false,
    skills: { enabled: false }, toolBash: false, toolJobs: false,
  })
  // A deliberately small window: 6,000 tokens is about 24,000 characters.
  await ctx.plugin(LlmLocal, { baseURL: `http://127.0.0.1:${m.port}/v1`, models: [{ id: 'test-model', contextWindow: 6000 }] })
  await ctx.plugin(TokenMeter)
  await ctx.plugin(ToolResultPruner, { thresholdChars: 3000, headChars: 1200, tailChars: 300 })
  // The pruner is a service; the compaction engine is what calls it before each step.
  await ctx.plugin(BasicCompactionEngine, { protectedInputChars: 512 })
  await new Promise(resolve => setTimeout(resolve, 100))
  gateway = new ShinraiGateway(ctx, {
    host: '127.0.0.1', port: 0, apiKey: API_KEY, product: 'corporate', provider: 'shinrai-local', model: 'test-model',
    coreReadUrl: `http://127.0.0.1:${c.port}/internal/read`, serviceKey: SERVICE_KEY, readTimeoutMs: 5000, maxRunMs: 30_000,
    cwd: tmpdir(), keepFinishedRunsMs: 60_000, maxBodyBytes: 4 * 1024 * 1024, maxConcurrentRuns: 4, timeZone: 'UTC', clarifyTimeoutMs: 1000, contextWindow: 6000,
    maxImages: 0, maxImageBytes: 1024 * 1024, maxImageDimension: 2048,
  })
  base = `http://127.0.0.1:${await gateway.start()}`
}, 30_000)

afterAll(async () => {
  await gateway?.close()
  await ctx?.fiber.dispose()
  model?.close()
  core?.close()
})

const auth = { authorization: `Bearer ${API_KEY}`, 'content-type': 'application/json' }

async function run(payload: Record<string, unknown>): Promise<Record<string, unknown>[]> {
  const started = await fetch(`${base}/v1/runs`, { method: 'POST', headers: auth, body: JSON.stringify(payload) })
  expect(started.status).toBe(202)
  const { run_id } = await started.json() as { run_id: string }
  const res = await fetch(`${base}/v1/runs/${run_id}/events`, { headers: { authorization: auth.authorization } })
  const out: Record<string, unknown>[] = []
  let buf = ''
  for await (const chunk of res.body as unknown as AsyncIterable<Uint8Array>) {
    buf += Buffer.from(chunk).toString('utf8')
    let nl: number
    while ((nl = buf.indexOf('\n')) >= 0) {
      const line = buf.slice(0, nl)
      buf = buf.slice(nl + 1)
      if (line.startsWith('data:')) out.push(JSON.parse(line.slice(5)) as Record<string, unknown>)
    }
  }
  return out
}

describe('shinrai gateway context management', () => {
  it('prunes an oversized tool result before the model reads it again', async () => {
    coreBody = {
      threads: Array.from({ length: 12 }, (_, i) => ({
        thread_id: `t-${i}`, subject: `Quarterly report ${i}`, snippet: `row ${i} `.repeat(120), last_message_at: '2026-11-15T09:00:00Z', unread: 0, message_count: 1,
      })),
    }
    script = r => r.messages.some(m => m.role === 'tool') ? text('Twelve threads.') : toolCall('email_list', { limit: 12 })
    modelRequests.length = 0
    const evs = await run({ input: 'What is in my inbox?', user_id: 'tenant-a', instructions: 'You are the SHINRAI Assistant.' })
    expect(evs.at(-1)).toMatchObject({ event: 'run.completed', output: 'Twelve threads.' })
    // Two model steps (the tool call, then the answer), and the page is told one result was shortened.
    expect(evs.at(-1)!['context']).toMatchObject({ window_tokens: 6000, steps: 2, history_dropped: 0, results_pruned: 1 })
    const seen = String(modelRequests.at(-1)!.messages.find(m => m.role === 'tool')!.content)
    // Core sent about 12 kB; the model is shown the head and the tail, with a marker where the middle was.
    expect(seen.length).toBeLessThan(3000)
    expect(seen).toContain('Quarterly report 0')
    expect(seen).not.toContain('Quarterly report 6')
  }, 30_000)

  it('fits a conversation that is too long for the model instead of failing the run', async () => {
    const history = Array.from({ length: 10 }, (_, i) => [
      { role: 'user', content: `Question ${i}: ${'please look into the supplier contract terms. '.repeat(30)}` },
      { role: 'assistant', content: `Answer ${i}: ${'the contract says payment is due in thirty days. '.repeat(30)}` },
    ]).flat()
    // The model server refuses a request over its window in the exact words the deployed llama.cpp uses.
    let refused = 0
    script = (r) => {
      if (flat(r).length > 20_000) {
        refused += 1
        return {
          status: 400,
          body: { error: { code: 400, message: 'request (9000 tokens) exceeds the available context size (6000 tokens), try increasing it', type: 'exceed_context_size_error', n_prompt_tokens: 9000, n_ctx: 6000 } },
        }
      }
      return text('Payment is due in thirty days.')
    }
    modelRequests.length = 0
    const evs = await run({ input: 'So when is payment due?', user_id: 'tenant-a', instructions: 'You are the SHINRAI Assistant.', conversation_history: history })
    expect(refused).toBe(0)
    expect(evs.at(-1)).toMatchObject({ event: 'run.completed', output: 'Payment is due in thirty days.' })
    const context = evs.at(-1)!['context'] as { history_dropped: number; used_tokens: number }
    expect(context.history_dropped).toBeGreaterThanOrEqual(7) // ten exchanges came in; two or three fit
    expect(context.used_tokens).toBe(110) // what the model reported for the step
    const sent = flat(modelRequests.at(-1)!)
    expect(sent).toContain('Question 9:') // the newest exchanges are kept
    expect(sent).not.toContain('Question 1:') // the oldest are not
    expect(sent).toContain('So when is payment due?')
    expect(String(modelRequests.at(-1)!.messages[0]!.content)).toMatch(/The \d+ oldest exchange\(s\) of this conversation were left out/)
  }, 30_000)


})
