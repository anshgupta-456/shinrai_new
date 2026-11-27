/**
 * The SHINRAI runtime contract over harness agents.
 *
 * SHINRAI Core already drives an agent runtime per product over HTTP:
 *
 *   GET  /health                       (no auth)
 *   POST /v1/runs {input, instructions?, user_id, conversation_history?, …} → 202 {run_id}
 *   GET  /v1/runs/{id}/events          data-only SSE, event name inside the JSON
 *   POST /v1/runs/{id}/stop · /approval · /clarify
 *
 * This gateway serves exactly that contract, so Core needs no code change: it
 * is pointed at this process instead of the previous runtime. Each run is one
 * fresh, in-memory harness agent: Core sends the conversation every run, the
 * agent is disposed when the run ends, and nothing is written to disk.
 *
 * @module @shristyverse/snh-shinrai-gateway/gateway
 */

import { randomUUID, timingSafeEqual } from 'node:crypto'
import { createServer } from 'node:http'
import type { IncomingMessage, Server, ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import type { Context } from '@shristyverse/cordis'
import type { AgentHandle } from '@shristyverse/snh-agent'
import type { ImageAttachmentRef } from '@shristyverse/snh-attachment'
import { createUserMessage } from '@shristyverse/snh-llm'
import type { ContentBlock } from '@shristyverse/snh-llm'
import { SessionId } from '@shristyverse/snh-session'
import type { Session, SessionEvent } from '@shristyverse/snh-session'
import { MemoryAttachments } from './attachments.ts'
import { exchangeSeed, fitExchanges, historyBudgetChars, parseHistory, toExchanges } from './history.ts'
import type { ShinraiProduct } from './read-channel.ts'
import { registerShinraiTools } from './tools.ts'
import type { ActionIntent, Handover } from './tools.ts'

/** Everything the gateway needs; secrets arrive here from the environment, never from cordis.yml. */
export interface GatewayOptions {
  readonly host: string
  readonly port: number
  /** Bearer key Core sends; at least 32 characters. */
  readonly apiKey: string
  readonly product: ShinraiProduct
  readonly provider: string
  readonly model: string
  readonly maxTokens?: number
  /** Core's internal read router as seen from this process. */
  readonly coreReadUrl: string
  /** Service key for Core's internal read router. */
  readonly serviceKey: string
  readonly readTimeoutMs: number
  /** Wall-clock cap per run; the agent is cancelled after it. */
  readonly maxRunMs: number
  /** Working directory recorded on each agent (no tool touches the filesystem). */
  readonly cwd: string
  /** How long a finished run's events stay readable for a late stream reader. */
  readonly keepFinishedRunsMs: number
  /** Request body limit in bytes. */
  readonly maxBodyBytes: number
  /** Runs allowed in flight at once; one more is refused with 429. */
  readonly maxConcurrentRuns: number
  /** IANA zone used to tell the model the current date and time; the process zone when absent. */
  readonly timeZone?: string
  /** How long a mid-run question waits for the human before the model is told to go on. */
  readonly clarifyTimeoutMs: number
  /** The model's context window in tokens; the replayed conversation is fitted to it. */
  readonly contextWindow: number
  /**
   * Page pictures one run may show the model. 0 keeps the runtime text-only (for a model that cannot read
   * images): the pictures Core attaches are then left out and the model is told so.
   */
  readonly maxImages: number
  /** Encoded bytes of one page picture. */
  readonly maxImageBytes: number
  /** Width and height of one page picture, in pixels. */
  readonly maxImageDimension: number
}

/**
 * One line telling the model what "today" is. Core's instructions carry no clock, and a model that guesses
 * the date books "tomorrow" on the wrong day. Computed once per run, so the prompt prefix stays stable
 * across the run's steps.
 * @param now - the run's start.
 * @param timeZone - IANA zone; the process zone when absent.
 * @returns the sentence appended to the run's system prompt.
 */
export function clockLine(now: Date, timeZone?: string): string {
  const zone = timeZone ?? Intl.DateTimeFormat().resolvedOptions().timeZone
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {
    timeZone: zone, weekday: 'long', year: 'numeric', month: 'long', day: 'numeric',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZoneName: 'longOffset',
  }).formatToParts(now).map(part => [part.type, part.value]))
  const name = parts['timeZoneName'] ?? 'GMT'
  const offset = name === 'GMT' ? 'UTC+00:00' : name.replace('GMT', 'UTC')
  return `Current date and time: ${parts['weekday']}, ${parts['day']} ${parts['month']} ${parts['year']}, ${parts['hour']}:${parts['minute']} `
    + `(${offset}, ${zone}). Use it for "today", "tomorrow" and every relative date, and write times as ISO-8601 with this UTC offset.`
}

/** Tenant ids as Core's read router accepts them; they name a folder and a database there. */
const SAFE_TENANT_ID = /^[a-z0-9._:-]{1,128}$/i

/** Core's read-scope ids (a project page's turn): `rs_` and 32 hex characters. They become a header value. */
const SAFE_READ_SCOPE = /^rs_[0-9a-f]{32}$/

const LOOPBACK_HOSTS = new Set(['127.0.0.1', '::1', '[::1]', 'localhost'])

/** True for an http(s) URL whose host is this machine's loopback. */
export function isLoopbackUrl(value: string): boolean {
  try {
    const url = new URL(value)
    return (url.protocol === 'http:' || url.protocol === 'https:') && LOOPBACK_HOSTS.has(url.hostname)
  } catch {
    return false
  }
}

type WireEvent = Record<string, unknown> & { event: string }

interface RunState {
  readonly id: string
  readonly sessionId: string
  readonly tenant: string
  /** Core's read scope for this run ('' = none): every read carries it back to Core. */
  readonly readScope: string
  readonly events: WireEvent[]
  readonly subscribers: Set<ServerResponse>
  readonly calls: Map<string, { name: string; startedAt: number }>
  readonly intents: Map<string, ActionIntent>
  readonly handovers: Map<string, Handover>
  /** Mid-run questions waiting for the human, by clarify id. */
  readonly clarifies: Map<string, (answer: string) => void>
  readonly usage: { input: number; output: number }
  /** What the page's context meter shows: the last model step's size and what was trimmed to fit. */
  readonly context: { lastStepTokens: number; steps: number; historyDropped: number; resultsPruned: number }
  /** Page pictures this run holds in memory; let go when the run ends. */
  readonly pictures: ImageAttachmentRef[]
  handle?: AgentHandle
  lastText: string
  terminal: boolean
  timer?: NodeJS.Timeout
}

/** Short one-line preview of a tool call's arguments for the activity trace. */
function preview(args: string): string {
  const flat = args.replace(/\s+/g, ' ').trim()
  return flat.length <= 120 ? flat : `${flat.slice(0, 117)}...`
}

function keyMatches(given: string, expected: string): boolean {
  const a = Buffer.from(given)
  const b = Buffer.from(expected)
  return a.length === b.length && timingSafeEqual(a, b)
}

/** One part of the current user turn, in the order Core sent it. */
export type InputPart =
  | { readonly type: 'text'; readonly text: string }
  /** A picture sent inline: its declared type and its bytes in base64. */
  | { readonly type: 'image'; readonly mediaType: string; readonly data: string }
  /** An image part that is not an inline picture (a link: this runtime fetches nothing). */
  | { readonly type: 'unreadable' }

/** The declared type and base64 body of a `data:` URL, or `null` for anything else. */
function inlinePicture(url: unknown): { mediaType: string; data: string } | null {
  if (typeof url !== 'string' || !url.startsWith('data:')) return null
  const comma = url.indexOf(',')
  if (comma < 0) return null
  const head = url.slice(5, comma)
  if (!head.endsWith(';base64')) return null
  return { mediaType: head.slice(0, -';base64'.length).toLowerCase(), data: url.slice(comma + 1) }
}

/**
 * The current user turn as ordered parts: plain text, or the text and page pictures of Core's multimodal
 * message. The order is kept because Core labels each picture with the line before it.
 */
export function inputParts(input: unknown): InputPart[] {
  if (typeof input === 'string') return [{ type: 'text', text: input }]
  if (!Array.isArray(input)) return []
  const parts: InputPart[] = []
  for (const message of input) {
    const content = (message as { content?: unknown } | null)?.content
    if (typeof content === 'string') parts.push({ type: 'text', text: content })
    if (!Array.isArray(content)) continue
    for (const part of content as Record<string, unknown>[]) {
      if (part?.['type'] === 'text' && typeof part['text'] === 'string') {
        parts.push({ type: 'text', text: part['text'] })
      } else if (part?.['type'] === 'image_url') {
        const picture = inlinePicture((part['image_url'] as { url?: unknown } | null | undefined)?.url)
        parts.push(picture === null ? { type: 'unreadable' } : { type: 'image', ...picture })
      }
    }
  }
  return parts
}

/**
 * Roughly what one picture costs the model, in the characters the history budget is counted in: vision
 * models of this family spend about one token per 28×28 pixels, and the budget counts three characters a token.
 */
export function pictureBudgetChars(picture: Pick<ImageAttachmentRef, 'width' | 'height'>): number {
  return Math.ceil(picture.width / 28) * Math.ceil(picture.height / 28) * 3
}

/** Serves SHINRAI Core's runtime contract for one product. */
export class ShinraiGateway {
  private server: Server | undefined
  private readonly runs = new Map<string, RunState>()
  private readonly bySession = new Map<string, RunState>()
  private readonly disposers: (() => void)[] = []
  private closing = false
  /** Where page pictures are held while a run uses them: in memory, and also the harness attachment service. */
  private readonly pictures: MemoryAttachments | undefined

  constructor(private readonly ctx: Context, private readonly options: GatewayOptions) {
    if (options.apiKey.length < 32) throw new Error('shinrai-gateway: api key must be at least 32 characters')
    // The Bearer key is the only gate on this port, so the port is never offered beyond this machine; the
    // laptop reaches it through an ssh forward. The same goes the other way for the service key.
    if (!LOOPBACK_HOSTS.has(options.host)) {
      throw new Error('shinrai-gateway: host must be a loopback address (127.0.0.1, ::1 or localhost)')
    }
    if (!isLoopbackUrl(options.coreReadUrl)) {
      throw new Error('shinrai-gateway: coreReadUrl must be a loopback http(s) URL: the service key never leaves this machine')
    }
    // The model adapter reads a message's pictures from the attachment service. This runtime provides its own,
    // in memory, because the shipped one writes to disk; a text-only deployment provides none. Created only
    // after the checks above, so a refused configuration leaves no service behind.
    this.pictures = options.maxImages > 0
      ? new MemoryAttachments(ctx, {
          maxImages: options.maxImages,
          maxImageBytes: options.maxImageBytes,
          maxImageDimension: options.maxImageDimension,
        })
      : undefined
    this.disposers.push(ctx.on('session/event', (session: Session, event: SessionEvent) => {
      const run = this.bySession.get(String(session.id))
      if (run !== undefined) this.onSessionEvent(run, event)
    }))
  }

  /** Start listening. @returns the bound port. */
  async start(): Promise<number> {
    this.server = createServer((req, res) => { void this.route(req, res) })
    await new Promise<void>((resolve, reject) => {
      this.server!.once('error', reject)
      this.server!.listen(this.options.port, this.options.host, () => resolve())
    })
    return (this.server.address() as AddressInfo).port
  }

  /** Stop accepting runs, cancel live ones, dispose their agents and close the listener. */
  async close(): Promise<void> {
    this.closing = true
    while (this.disposers.length > 0) this.disposers.pop()?.()
    const runs = [...this.runs.values()]
    for (const run of runs) this.finish(run, { event: 'run.cancelled' })
    await Promise.allSettled(runs.map(run => run.handle?.dispose()))
    this.runs.clear()
    this.bySession.clear()
    await new Promise<void>(resolve => {
      if (this.server === undefined) return resolve()
      this.server.closeAllConnections()
      this.server.close(() => resolve())
    })
  }

  // ── HTTP ───────────────────────────────────────────────────────────────────

  private async route(req: IncomingMessage, res: ServerResponse): Promise<void> {
    try {
      const url = new URL(req.url ?? '/', 'http://gateway')
      const path = url.pathname.replace(/\/+$/, '') || '/'
      if (req.method === 'GET' && path === '/health') {
        return this.json(res, 200, { status: 'ok', platform: 'shinrai-harness', product: this.options.product })
      }
      const auth = req.headers.authorization ?? ''
      const given = auth.startsWith('Bearer ') ? auth.slice(7) : ''
      if (!keyMatches(given, this.options.apiKey)) return this.json(res, 401, { error: 'invalid api key' })

      if (req.method === 'POST' && path === '/v1/runs') return await this.createRun(req, res)
      const m = /^\/v1\/runs\/([A-Za-z0-9_-]{1,80})\/(events|stop|approval|clarify)$/.exec(path)
      if (m === null) return this.json(res, 404, { error: 'not found' })
      const run = this.runs.get(m[1]!)
      if (run === undefined) return this.json(res, 404, { error: 'unknown run' })
      if (m[2] === 'events' && req.method === 'GET') return this.stream(run, res)
      if (m[2] === 'stop' && req.method === 'POST') {
        run.handle?.agent.cancel({ kind: 'user' })
        if (run.handle === undefined) this.finish(run, { event: 'run.cancelled' })
        return this.json(res, 200, { status: 'stopping' })
      }
      // Harness-native approvals are never an execution path for SHINRAI; nothing here asks for one.
      if (m[2] === 'approval' && req.method === 'POST') return this.json(res, 200, { status: 'denied' })
      if (m[2] === 'clarify' && req.method === 'POST') return await this.answerClarify(run, req, res)
      return this.json(res, 405, { error: 'method not allowed' })
    } catch (error) {
      if (!res.headersSent) this.json(res, 500, { error: error instanceof Error ? error.message : 'internal error' })
      else res.end()
    }
  }

  private json(res: ServerResponse, status: number, body: unknown): void {
    res.writeHead(status, { 'content-type': 'application/json', 'cache-control': 'no-store' })
    res.end(JSON.stringify(body))
  }

  private async readBody(req: IncomingMessage): Promise<unknown> {
    const chunks: Buffer[] = []
    let size = 0
    for await (const chunk of req) {
      size += (chunk as Buffer).length
      if (size > this.options.maxBodyBytes) throw new RangeError('request body too large')
      chunks.push(chunk as Buffer)
    }
    return JSON.parse(Buffer.concat(chunks).toString('utf8'))
  }

  // ── runs ───────────────────────────────────────────────────────────────────

  private async createRun(req: IncomingMessage, res: ServerResponse): Promise<void> {
    if (this.closing) return this.json(res, 503, { error: 'shutting down' })
    let body: Record<string, unknown>
    try {
      const parsed = await this.readBody(req)
      if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) throw new TypeError('body must be an object')
      body = parsed as Record<string, unknown>
    } catch (error) {
      return this.json(res, error instanceof RangeError ? 413 : 400, { error: error instanceof Error ? error.message : 'bad request' })
    }
    const parts = inputParts(body['input'])
    const text = parts.flatMap(part => part.type === 'text' ? [part.text] : []).join('\n')
    if (text.trim() === '') return this.json(res, 400, { error: 'input is required' })
    const instructions = typeof body['instructions'] === 'string' ? body['instructions'] : ''
    // The tenant is Core's key-gated binding for this run; the model never sees or sets it.
    const tenant = typeof body['user_id'] === 'string' ? body['user_id'] : ''
    // Absent is allowed (every tool then fails closed); a malformed one is a caller bug and is refused here,
    // before it can become a header value or a path on Core's side.
    if (tenant !== '' && (!SAFE_TENANT_ID.test(tenant) || tenant.includes('..'))) {
      return this.json(res, 400, { error: 'invalid user_id' })
    }
    // A project page's turn: Core's scope id, sent back on every read. Same rule as the tenant: it becomes a header
    // value, so anything but Core's own shape is refused here.
    const readScope = body['read_scope'] === undefined ? '' : body['read_scope']
    if (typeof readScope !== 'string' || (readScope !== '' && !SAFE_READ_SCOPE.test(readScope))) {
      return this.json(res, 400, { error: 'invalid read_scope' })
    }
    let live = 0
    for (const run of this.runs.values()) if (!run.terminal) live += 1
    if (live >= this.options.maxConcurrentRuns) return this.json(res, 429, { error: 'too many runs in flight' })
    const history = parseHistory(body['conversation_history'])

    const id = `run_${randomUUID().replaceAll('-', '')}`
    const run: RunState = {
      id,
      sessionId: `shinrai-${id}`,
      tenant,
      readScope,
      events: [],
      subscribers: new Set(),
      calls: new Map(),
      intents: new Map(),
      handovers: new Map(),
      clarifies: new Map(),
      usage: { input: 0, output: 0 },
      context: { lastStepTokens: 0, steps: 0, historyDropped: 0, resultsPruned: 0 },
      pictures: [],
      lastText: '',
      terminal: false,
    }
    this.runs.set(id, run)
    this.bySession.set(run.sessionId, run)
    this.json(res, 202, { run_id: id, status: 'started' })
    void this.startAgent(run, parts, text, instructions, history)
  }

  /**
   * The run's input as message content: text as it came, each page picture held in memory and referenced in
   * its place. A picture that cannot be shown — over the count or size limit, not a JPEG or PNG, not sent
   * inline, or a text-only deployment — is left out, and the model is told how many were, so it does not
   * answer as if it had seen them.
   */
  private async admit(run: RunState, parts: readonly InputPart[]): Promise<ContentBlock[]> {
    const content: ContentBlock[] = []
    let leftOut = 0
    for (const part of parts) {
      if (part.type === 'text') {
        content.push({ type: 'text', text: part.text })
        continue
      }
      const mediaType = part.type !== 'image' ? undefined
        : part.mediaType === 'image/jpeg' ? 'image/jpeg' as const
          : part.mediaType === 'image/png' ? 'image/png' as const : undefined
      if (part.type !== 'image' || mediaType === undefined || this.pictures === undefined
        || run.terminal || run.pictures.length >= this.options.maxImages) {
        leftOut += 1
        continue
      }
      try {
        const ref = await this.pictures.saveImage({ data: Buffer.from(part.data, 'base64'), mediaType })
        run.pictures.push(ref)
        content.push({ type: 'image', attachment: ref })
      } catch {
        leftOut += 1
      }
    }
    if (leftOut > 0) {
      content.push({ type: 'text', text: `[${leftOut} page picture(s) were attached but could not be shown to you; for those pages rely on the text.]` })
    }
    return content
  }

  /** Drop the pictures a run holds. Safe to call more than once. */
  private letGo(run: RunState): void {
    this.pictures?.release(run.pictures.splice(0))
  }

  private async startAgent(
    run: RunState,
    parts: readonly InputPart[],
    text: string,
    instructions: string,
    history: ReturnType<typeof parseHistory>,
  ): Promise<void> {
    const o = this.options
    const content = await this.admit(run, parts)
    // A run stopped while its pictures were being taken in has already ended; nothing may stay held.
    if (run.terminal) return this.letGo(run)
    // A conversation too long for the model would fail the run at the model server, so the oldest
    // exchanges are left out and the model is told so. Pictures take room in the same window.
    const fixed = instructions.length + text.length + run.pictures.reduce((sum, picture) => sum + pictureBudgetChars(picture), 0)
    const fitted = fitExchanges(toExchanges(history), historyBudgetChars(o.contextWindow, fixed))
    run.context.historyDropped = fitted.dropped
    const clock = clockLine(new Date(), o.timeZone) + (fitted.dropped === 0
      ? ''
      : ` The ${fitted.dropped} oldest exchange(s) of this conversation were left out to fit your context window; say so if the user asks about them.`)
    try {
      const handle = await this.ctx.agents.create({
        sessionId: SessionId(run.sessionId),
        meta: { cwd: o.cwd },
        seed: exchangeSeed(fitted.kept, o.provider, o.model),
        agentOptions: {
          provider: o.provider,
          model: o.model,
          ...(o.maxTokens === undefined ? {} : { maxTokens: o.maxTokens }),
        },
        setup: (agentCtx: Context) => {
          // Core's instructions plus the clock are the WHOLE system prompt, for every run: nothing another
          // harness plugin contributes may sit beside the persona.
          const system = instructions.trim() === '' ? clock : `${instructions}\n\n${clock}`
          agentCtx.systemPrompt.section({ name: 'shinrai-run-instructions', order: 0, text: system, complete: true })
          registerShinraiTools(agentCtx.tools, {
            baseUrl: o.coreReadUrl,
            serviceKey: o.serviceKey,
            tenant: run.tenant,
            product: o.product,
            timeoutMs: o.readTimeoutMs,
            ...(run.readScope === '' ? {} : { scope: run.readScope }),
          }, {
            onIntent: (callId, intent) => { run.intents.set(callId, intent) },
            onHandover: (callId, handover) => { run.handovers.set(callId, handover) },
            onClarify: (question, choices, signal) => this.askHuman(run, question, choices, signal),
          }, o.timeZone)
        },
      })
      run.handle = handle
      if (run.terminal) {
        this.letGo(run)
        await handle.dispose()
        return
      }
      run.timer = setTimeout(() => { handle.agent.cancel({ kind: 'hook', reason: 'run time limit' }) }, o.maxRunMs)
      handle.agent.followup(createUserMessage({ content, source: { kind: 'user' } }))
    } catch (error) {
      this.finish(run, { event: 'run.failed', error: error instanceof Error ? error.message : 'agent start failed' })
    }
  }

  private onSessionEvent(run: RunState, event: SessionEvent): void {
    if (run.terminal) return
    // The pruner's event is declared outside this package's types; it marks one tool result shortened to fit.
    if ((event.type as string) === 'compaction/prune') {
      run.context.resultsPruned += 1
      return
    }
    switch (event.type) {
      case 'assistant/chunk': {
        const chunk = event.data.chunk
        if (chunk.type === 'text-delta' && chunk.text !== '') this.emit(run, { event: 'message.delta', delta: chunk.text })
        else if (chunk.type === 'reasoning-delta' && chunk.text !== '') this.emit(run, { event: 'reasoning.available', text: chunk.text })
        break
      }
      case 'assistant/message': {
        if (event.data.interrupted === true) break
        const text = event.data.message.content
          .filter((block): block is Extract<typeof block, { type: 'text' }> => block.type === 'text')
          .map(block => block.text)
          .join('')
        if (text.trim() !== '') run.lastText = text
        run.context.steps += 1
        if (event.data.usage !== undefined) {
          // The harness counts cached and uncached input separately (a model server that reuses its prompt
          // cache reports only the new tokens as input). The prompt the model actually held is their sum.
          const usage = event.data.usage
          const prompt = usage.inputTokens + (usage.cacheReadTokens ?? 0) + (usage.cacheWriteTokens ?? 0)
          run.usage.input += prompt
          run.usage.output += usage.outputTokens
          // The conversation as the model last saw it, plus what it then wrote: how full the window is now.
          run.context.lastStepTokens = prompt + usage.outputTokens
        }
        break
      }
      case 'tool/call': {
        run.calls.set(String(event.data.callId), { name: event.data.name, startedAt: Date.now() })
        this.emit(run, { event: 'tool.started', tool: event.data.name, preview: preview(event.data.arguments) })
        break
      }
      case 'tool/result': {
        const block = event.data.message.content[0]
        const callId = String(block.toolCallId)
        const call = run.calls.get(callId)
        const name = call?.name ?? 'tool'
        this.emit(run, {
          event: 'tool.completed',
          tool: name,
          duration: call === undefined ? 0 : (Date.now() - call.startedAt) / 1000,
          error: block.isError === true,
        })
        const intent = run.intents.get(callId)
        if (intent !== undefined && block.isError !== true) this.emit(run, { event: 'tool.result', tool: name, action_intent: intent })
        const handover = run.handovers.get(callId)
        if (handover !== undefined && block.isError !== true) this.emit(run, { event: 'tool.result', tool: name, handover })
        break
      }
      case 'turn/end': {
        const reason = event.data.reason
        if (reason.kind === 'completed' || reason.kind === 'max-tokens') {
          this.finish(run, {
            event: 'run.completed',
            output: run.lastText,
            usage: { input_tokens: run.usage.input, output_tokens: run.usage.output, total_tokens: run.usage.input + run.usage.output },
            context: {
              used_tokens: run.context.lastStepTokens,
              window_tokens: this.options.contextWindow,
              steps: run.context.steps,
              history_dropped: run.context.historyDropped,
              results_pruned: run.context.resultsPruned,
            },
          })
        } else if (reason.kind === 'aborted') {
          this.finish(run, { event: 'run.cancelled' })
        } else if (reason.kind === 'error') {
          this.finish(run, { event: 'run.failed', error: reason.error.message })
        } else {
          this.finish(run, { event: 'run.failed', error: `turn ended: ${reason.kind}` })
        }
        break
      }
      default:
        break
    }
  }

  /**
   * Put a question to the human through Core (`clarify.request`) and wait for the answer, the run's end,
   * the tool's cancellation or the time limit, whichever comes first.
   * @returns the answer, or an empty string when none arrived.
   */
  private askHuman(run: RunState, question: string, choices: readonly string[], signal: AbortSignal | undefined): Promise<string> {
    if (run.terminal) return Promise.resolve('')
    const id = `clr_${randomUUID().replaceAll('-', '')}`
    return new Promise<string>((resolve) => {
      const settle = (answer: string): void => {
        clearTimeout(timer)
        signal?.removeEventListener('abort', onAbort)
        run.clarifies.delete(id)
        resolve(answer)
      }
      const onAbort = (): void => settle('')
      const timer = setTimeout(() => settle(''), this.options.clarifyTimeoutMs)
      signal?.addEventListener('abort', onAbort, { once: true })
      run.clarifies.set(id, settle)
      this.emit(run, { event: 'clarify.request', clarify_id: id, question, ...(choices.length === 0 ? {} : { choices: [...choices] }) })
    })
  }

  private async answerClarify(run: RunState, req: IncomingMessage, res: ServerResponse): Promise<void> {
    let body: Record<string, unknown> | null
    try {
      body = await this.readBody(req) as Record<string, unknown> | null
    } catch (error) {
      return this.json(res, error instanceof RangeError ? 413 : 400, { error: 'bad request' })
    }
    const id = typeof body?.['clarify_id'] === 'string' ? body['clarify_id'] : ''
    const response = typeof body?.['response'] === 'string' ? body['response'] : ''
    const settle = run.clarifies.get(id)
    if (settle === undefined) return this.json(res, 404, { error: 'no such question is waiting' })
    if (response.trim() === '') return this.json(res, 400, { error: 'response is required' })
    settle(response.slice(0, 4000))
    this.json(res, 200, { status: 'answered' })
  }

  private emit(run: RunState, event: WireEvent): void {
    const frame = { ...event, run_id: run.id }
    run.events.push(frame)
    const line = `data: ${JSON.stringify(frame)}\n\n`
    for (const res of run.subscribers) res.write(line)
  }

  private finish(run: RunState, event: WireEvent): void {
    if (run.terminal) return
    this.emit(run, event)
    run.terminal = true
    if (run.timer !== undefined) clearTimeout(run.timer)
    // Every model step of the run is over, so its pictures are no longer needed.
    this.letGo(run)
    for (const answer of [...run.clarifies.values()]) answer('')
    run.clarifies.clear()
    for (const res of run.subscribers) res.end(': stream closed\n\n')
    run.subscribers.clear()
    this.bySession.delete(run.sessionId)
    const handle = run.handle
    if (handle !== undefined) setImmediate(() => { void handle.dispose().catch(() => undefined) })
    setTimeout(() => { this.runs.delete(run.id) }, this.options.keepFinishedRunsMs).unref()
  }

  private stream(run: RunState, res: ServerResponse): void {
    res.writeHead(200, {
      'content-type': 'text/event-stream',
      'cache-control': 'no-store',
      connection: 'keep-alive',
    })
    for (const frame of run.events) res.write(`data: ${JSON.stringify(frame)}\n\n`)
    if (run.terminal) {
      res.end(': stream closed\n\n')
      return
    }
    run.subscribers.add(res)
    const keepalive = setInterval(() => res.write(': keepalive\n\n'), 15_000)
    res.on('close', () => {
      clearInterval(keepalive)
      run.subscribers.delete(res)
    })
  }
}
