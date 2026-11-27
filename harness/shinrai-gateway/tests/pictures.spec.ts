/**
 * Page pictures: SHINRAI Core attaches the pictures of scanned pages to a run, and they must reach the model —
 * in place, unchanged, held in memory only while the run uses them.
 *
 * The first half drives the gateway end to end over the real harness spine and the real local-model adapter,
 * with a fake OpenAI-compatible model recording what it was sent. The second half pins the in-memory
 * attachment service on its own.
 */
import { createServer } from 'node:http'
import type { IncomingMessage, Server, ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { Context } from '@shristyverse/cordis'
import * as Spine from '@shristyverse/snh-agent-spine-demo'
import * as LlmLocal from '@shristyverse/snh-llm-local'
import { MemoryAttachments, pictureHeader } from '../src/attachments.ts'
import { inputParts, pictureBudgetChars, ShinraiGateway } from '../src/gateway.ts'
import type { GatewayOptions } from '../src/gateway.ts'

const API_KEY = 'a'.repeat(48)

/** A JPEG that is only its header: enough for a type and a size, which is all this runtime reads. */
function jpeg(width: number, height: number, salt = 0): Buffer {
  return Buffer.from([
    0xff, 0xd8,
    0xff, 0xe0, 0x00, 0x10, 0x4a, 0x46, 0x49, 0x46, 0x00, 0x01, 0x01, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00, 0x00,
    0xff, 0xfe, 0x00, 0x03, salt,                                               // a comment segment, to vary the bytes
    0xff, 0xc0, 0x00, 0x11, 0x08, height >> 8, height & 0xff, width >> 8, width & 0xff,
    0x03, 0x01, 0x22, 0x00, 0x02, 0x11, 0x01, 0x03, 0x11, 0x01,
    0xff, 0xd9,
  ])
}
/** A real 1×1 PNG. */
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64')

const dataUrl = (type: string, bytes: Buffer): string => `data:${type};base64,${bytes.toString('base64')}`
const picture = (type: string, bytes: Buffer) => ({ type: 'image_url', image_url: { url: dataUrl(type, bytes) } })
const label = (n: number) => ({ type: 'text', text: `[source ${n} · page ${n} · doc-${n}]` })

type Chunk = Record<string, unknown>
type Part = { type: string; text?: string; image_url?: { url: string } }
interface ModelRequest { messages: { role: string; content: string | Part[] }[] }

let script: (request: ModelRequest) => Chunk[] | 'hang' = () => []
const modelRequests: ModelRequest[] = []
const answer = (t: string): Chunk[] => [
  { choices: [{ index: 0, delta: { content: t }, finish_reason: 'stop' }] },
  { choices: [], usage: { prompt_tokens: 900, completion_tokens: 6, total_tokens: 906 } },
]

let model: Server
let modelPort: number
let ctx: Context
let gateway: ShinraiGateway
let base: string
let options: GatewayOptions

const store = (): MemoryAttachments => ctx.get('attachments') as MemoryAttachments

beforeAll(async () => {
  model = createServer((req: IncomingMessage, res: ServerResponse) => {
    void (async () => {
      const parts: Buffer[] = []
      for await (const part of req) parts.push(part as Buffer)
      const request = JSON.parse(Buffer.concat(parts).toString('utf8')) as ModelRequest
      modelRequests.push(request)
      const reply = script(request)
      res.writeHead(200, { 'content-type': 'text/event-stream' })
      if (reply === 'hang') {
        res.write(`data: ${JSON.stringify({ choices: [{ index: 0, delta: { content: 'looking' } }] })}\n\n`)
        return
      }
      for (const chunk of reply) res.write(`data: ${JSON.stringify(chunk)}\n\n`)
      res.end('data: [DONE]\n\n')
    })()
  })
  await new Promise<void>(resolve => model.listen(0, '127.0.0.1', () => resolve()))
  modelPort = (model.address() as AddressInfo).port

  ctx = new Context()
  await ctx.plugin(Spine, {
    includeHarnessIdentity: false, includeRuntimeContext: false, workspaceContext: false,
    skills: { enabled: false }, toolBash: false, toolJobs: false,
  })
  await ctx.plugin(LlmLocal, {
    baseURL: `http://127.0.0.1:${modelPort}/v1`,
    models: [{ id: 'test-model', inputModalities: ['text', 'image'] }],
  })
  await new Promise(resolve => setTimeout(resolve, 100))
  options = {
    host: '127.0.0.1', port: 0, apiKey: API_KEY, product: 'corporate', provider: 'shinrai-local', model: 'test-model',
    coreReadUrl: 'http://127.0.0.1:9/internal/read', serviceKey: 's'.repeat(48), readTimeoutMs: 2000, maxRunMs: 20_000,
    cwd: tmpdir(), keepFinishedRunsMs: 60_000, maxBodyBytes: 4 * 1024 * 1024, maxConcurrentRuns: 4, timeZone: 'UTC',
    clarifyTimeoutMs: 1000, contextWindow: 32_768,
    maxImages: 2, maxImageBytes: 1000, maxImageDimension: 2048,
  }
  gateway = new ShinraiGateway(ctx, options)
  base = `http://127.0.0.1:${await gateway.start()}`
}, 30_000)

afterAll(async () => {
  await gateway?.close()
  await ctx?.fiber.dispose()
  model?.close()
})

const auth = { authorization: `Bearer ${API_KEY}`, 'content-type': 'application/json' }

async function start(at: string, payload: Record<string, unknown>): Promise<string> {
  const res = await fetch(`${at}/v1/runs`, { method: 'POST', headers: auth, body: JSON.stringify(payload) })
  expect(res.status).toBe(202)
  return (await res.json() as { run_id: string }).run_id
}

async function events(at: string, runId: string, onEvent?: (e: Record<string, unknown>) => void): Promise<Record<string, unknown>[]> {
  const res = await fetch(`${at}/v1/runs/${runId}/events`, { headers: { authorization: auth.authorization } })
  const out: Record<string, unknown>[] = []
  let buf = ''
  for await (const chunk of res.body as unknown as AsyncIterable<Uint8Array>) {
    buf += Buffer.from(chunk).toString('utf8')
    let nl: number
    while ((nl = buf.indexOf('\n')) >= 0) {
      const line = buf.slice(0, nl)
      buf = buf.slice(nl + 1)
      if (!line.startsWith('data:')) continue
      const ev = JSON.parse(line.slice(5)) as Record<string, unknown>
      out.push(ev)
      onEvent?.(ev)
    }
  }
  return out
}

/** The content parts of the last user message the model was sent. */
const userParts = (request: ModelRequest): Part[] => {
  const content = request.messages.filter(m => m.role === 'user').at(-1)!.content
  return typeof content === 'string' ? [{ type: 'text', text: content }] : content
}

describe('page pictures through the gateway', () => {
  it('reach the model in place, byte for byte, each after the line that labels it', async () => {
    const scan = jpeg(1024, 724)
    script = () => answer('The stamp is red.')
    modelRequests.length = 0
    const runId = await start(base, {
      user_id: 'tenant-a',
      instructions: 'You are the SHINRAI Assistant.',
      input: [{ role: 'user', content: [{ type: 'text', text: 'What colour is the stamp?' }, label(1), picture('image/jpeg', scan), label(2), picture('image/png', PNG)] }],
    })
    const evs = await events(base, runId)
    expect(evs.at(-1)).toMatchObject({ event: 'run.completed', output: 'The stamp is red.' })
    const parts = userParts(modelRequests[0]!)
    expect(parts.map(p => p.type)).toEqual(['text', 'text', 'image_url', 'text', 'image_url'])
    expect(parts[0]!.text).toBe('What colour is the stamp?')
    expect(parts[1]!.text).toBe('[source 1 · page 1 · doc-1]')
    expect(parts[2]!.image_url!.url).toBe(dataUrl('image/jpeg', scan))
    expect(parts[3]!.text).toBe('[source 2 · page 2 · doc-2]')
    expect(parts[4]!.image_url!.url).toBe(dataUrl('image/png', PNG))
    // Nothing tells the model a picture was missing, because none was.
    expect(JSON.stringify(parts)).not.toContain('could not be shown')
    // The run is over: nothing of it is still held.
    expect(store().count).toBe(0)
  }, 30_000)

  it('leaves out what it cannot show and tells the model how many', async () => {
    script = () => answer('ok')
    modelRequests.length = 0
    const runId = await start(base, {
      user_id: 'tenant-a',
      input: [{
        role: 'user',
        content: [
          { type: 'text', text: 'Read these pages.' },
          picture('image/jpeg', jpeg(800, 600, 1)),
          picture('image/webp', Buffer.from('RIFF....WEBPVP8 ')),                  // a type this runtime does not take
          picture('image/jpeg', Buffer.from('not a jpeg at all')),                  // bytes that are not what they claim
          { type: 'image_url', image_url: { url: 'https://example.com/page.jpg' } }, // a link: nothing is fetched
          picture('image/jpeg', jpeg(4000, 600, 2)),                                // wider than the limit
          picture('image/jpeg', Buffer.concat([jpeg(800, 600, 3), Buffer.alloc(1200)])), // more bytes than the limit
          picture('image/png', jpeg(800, 600, 4)),                                  // a JPEG declared as PNG
          picture('image/jpeg', jpeg(640, 480, 5)),
          picture('image/jpeg', jpeg(320, 240, 6)),                                 // a third good one: over the count
        ],
      }],
    })
    await events(base, runId)
    const parts = userParts(modelRequests[0]!)
    expect(parts.filter(p => p.type === 'image_url').map(p => p.image_url!.url)).toEqual([
      dataUrl('image/jpeg', jpeg(800, 600, 1)),
      dataUrl('image/jpeg', jpeg(640, 480, 5)),
    ])
    expect(parts.at(-1)!.text).toBe('[7 page picture(s) were attached but could not be shown to you; for those pages rely on the text.]')
    expect(store().count).toBe(0)
  }, 30_000)

  it('holds a picture only while a run uses it: a stopped run lets go at once', async () => {
    script = () => 'hang'
    const runId = await start(base, {
      user_id: 'tenant-a',
      input: [{ role: 'user', content: [{ type: 'text', text: 'Look at this.' }, picture('image/jpeg', jpeg(500, 500, 9))] }],
    })
    let stopped = false
    const evs = await events(base, runId, (ev) => {
      if (ev['event'] === 'message.delta' && !stopped) {
        stopped = true
        expect(store().count).toBe(1) // the model is reading it right now
        void fetch(`${base}/v1/runs/${runId}/stop`, { method: 'POST', headers: auth })
      }
    })
    expect(evs.at(-1)!['event']).toBe('run.cancelled')
    expect(store().count).toBe(0)
  }, 30_000)

  it('counts pictures against the conversation that is replayed', async () => {
    // Ten exchanges of 4,300 characters fit a 32,768-token window on their own; two page pictures do not fit beside them.
    const history = Array.from({ length: 10 }, (_, i) => [
      { role: 'user', content: `question ${i} ${'q'.repeat(2100)}` },
      { role: 'assistant', content: `answer ${i} ${'a'.repeat(2100)}` },
    ]).flat()
    script = () => answer('ok')
    const plain = await events(base, await start(base, { user_id: 'tenant-a', input: 'And now?', conversation_history: history }))
    expect((plain.at(-1)!['context'] as { history_dropped: number }).history_dropped).toBe(0)
    const withPages = await events(base, await start(base, {
      user_id: 'tenant-a',
      conversation_history: history,
      input: [{ role: 'user', content: [{ type: 'text', text: 'And now?' }, picture('image/jpeg', jpeg(1024, 724, 7)), picture('image/jpeg', jpeg(1024, 724, 8))] }],
    }))
    expect((withPages.at(-1)!['context'] as { history_dropped: number }).history_dropped).toBeGreaterThan(0)
    expect(pictureBudgetChars({ width: 1024, height: 724 })).toBe(37 * 26 * 3)
    expect(pictureBudgetChars({ width: 28, height: 28 })).toBe(3)
  }, 30_000)

  it('a text-only deployment shows none, says so, and provides no attachment service', async () => {
    const lone = new Context()
    await lone.plugin(Spine, {
      includeHarnessIdentity: false, includeRuntimeContext: false, workspaceContext: false,
      skills: { enabled: false }, toolBash: false, toolJobs: false,
    })
    await lone.plugin(LlmLocal, { baseURL: `http://127.0.0.1:${modelPort}/v1`, models: [{ id: 'test-model' }] })
    await new Promise(resolve => setTimeout(resolve, 100))
    const textOnly = new ShinraiGateway(lone, { ...options, maxImages: 0 })
    const at = `http://127.0.0.1:${await textOnly.start()}`
    try {
      expect(lone.get('attachments')).toBeUndefined()
      script = () => answer('ok')
      modelRequests.length = 0
      const evs = await events(at, await start(at, {
        user_id: 'tenant-a',
        input: [{ role: 'user', content: [{ type: 'text', text: 'What is on the page?' }, label(1), picture('image/jpeg', jpeg(800, 600))] }],
      }))
      expect(evs.at(-1)!['event']).toBe('run.completed')
      const sent = modelRequests[0]!.messages.filter(m => m.role === 'user').at(-1)!.content
      expect(JSON.stringify(sent)).not.toContain('image_url')
      expect(JSON.stringify(sent)).toContain('[1 page picture(s) were attached but could not be shown to you')
    } finally {
      await textOnly.close()
      await lone.fiber.dispose()
    }
  }, 30_000)

  it('a refused configuration leaves no attachment service behind', async () => {
    const bare = new Context()
    expect(() => new ShinraiGateway(bare, { ...options, host: '0.0.0.0' })).toThrow(/loopback/)
    expect(bare.get('attachments')).toBeUndefined()
    await bare.fiber.dispose()
  })
})

describe('inputParts', () => {
  it('keeps text and inline pictures in order, and marks anything else unreadable', () => {
    expect(inputParts('hello')).toEqual([{ type: 'text', text: 'hello' }])
    expect(inputParts(undefined)).toEqual([])
    expect(inputParts([{ role: 'user', content: 'plain' }])).toEqual([{ type: 'text', text: 'plain' }])
    expect(inputParts([{
      role: 'user',
      content: [
        { type: 'text', text: 'a' },
        { type: 'image_url', image_url: { url: 'data:IMAGE/JPEG;base64,QUJD' } },
        { type: 'image_url', image_url: { url: 'data:image/png,not-base64' } },
        { type: 'image_url', image_url: { url: 'file:///etc/passwd' } },
        // A link dressed to look like an inline picture is still a link.
        { type: 'image_url', image_url: { url: 'https://example.com/a;base64,QUJD' } },
        { type: 'image_url' },
        { type: 'audio', data: 'x' },
        { type: 'text', text: 'b' },
      ],
    }])).toEqual([
      { type: 'text', text: 'a' },
      { type: 'image', mediaType: 'image/jpeg', data: 'QUJD' },
      { type: 'unreadable' },
      { type: 'unreadable' },
      { type: 'unreadable' },
      { type: 'unreadable' },
      { type: 'text', text: 'b' },
    ])
  })
})

describe('MemoryAttachments', () => {
  let own: Context
  let pictures: MemoryAttachments
  beforeAll(() => {
    own = new Context()
    pictures = new MemoryAttachments(own, { maxImages: 3, maxImageBytes: 500, maxImageDimension: 1200 })
  })
  afterAll(async () => { await own.fiber.dispose() })

  it('reads type and size from a JPEG or PNG header, and nothing from anything else', () => {
    expect(pictureHeader(jpeg(1024, 724))).toEqual({ mediaType: 'image/jpeg', width: 1024, height: 724 })
    expect(pictureHeader(PNG)).toEqual({ mediaType: 'image/png', width: 1, height: 1 })
    expect(pictureHeader(Buffer.from('GIF89a..........................'))).toBeNull()
    expect(pictureHeader(Buffer.alloc(0))).toBeNull()
    expect(pictureHeader(jpeg(10, 10).subarray(0, 28))).toBeNull() // cut off inside the frame header
    expect(pictureHeader(PNG.subarray(0, 20))).toBeNull()
    // An IHDR chunk in the right place is not a PNG without the signature in front of it.
    const unsigned = Buffer.from(PNG)
    unsigned[0] = 0x00
    expect(pictureHeader(unsigned)).toBeNull()
    // A JPEG with its frame header missing has no size to report.
    expect(pictureHeader(Buffer.from([0xff, 0xd8, 0xff, 0xda, 0x00, 0x02, 0xff, 0xd9]))).toBeNull()
  })

  it('stores a picture once per content and drops it when the last holder lets go', async () => {
    const page = jpeg(600, 800, 42)
    const first = await pictures.saveImage({ data: page, mediaType: 'image/jpeg' })
    const second = await pictures.saveImage({ data: Buffer.from(page), mediaType: 'image/jpeg' })
    expect(second).toEqual(first)
    expect(first).toMatchObject({ mediaType: 'image/jpeg', bytes: page.length, width: 600, height: 800 })
    expect(String(first.attachmentId)).toMatch(/^[0-9a-f]{64}$/)
    expect(pictures.count).toBe(1)
    expect(Buffer.from((await pictures.readImage(first)).data).equals(page)).toBe(true)
    pictures.release([first])
    expect(pictures.count).toBe(1) // the other holder still has it
    pictures.release([second])
    expect(pictures.count).toBe(0)
    await expect(pictures.readImage(first)).rejects.toMatchObject({ code: 'ATTACHMENT_NOT_FOUND' })
    pictures.release([first]) // letting go twice is harmless
    expect(pictures.count).toBe(0)
  })

  it('refuses what is not a picture it can vouch for', async () => {
    await expect(pictures.saveImage({ data: Buffer.alloc(0), mediaType: 'image/jpeg' })).rejects.toMatchObject({ code: 'IMAGE_TOO_LARGE' })
    await expect(pictures.saveImage({ data: Buffer.concat([jpeg(10, 10), Buffer.alloc(600)]), mediaType: 'image/jpeg' })).rejects.toMatchObject({ code: 'IMAGE_TOO_LARGE' })
    await expect(pictures.saveImage({ data: Buffer.from('plain text'), mediaType: 'image/jpeg' })).rejects.toMatchObject({ code: 'INVALID_IMAGE' })
    await expect(pictures.saveImage({ data: PNG, mediaType: 'image/jpeg' })).rejects.toMatchObject({ code: 'IMAGE_TYPE_MISMATCH' })
    await expect(pictures.saveImage({ data: jpeg(1201, 10), mediaType: 'image/jpeg' })).rejects.toMatchObject({ code: 'IMAGE_DIMENSION_TOO_LARGE' })
    await expect(pictures.saveImage({ data: jpeg(0, 10), mediaType: 'image/jpeg' })).rejects.toMatchObject({ code: 'IMAGE_DIMENSION_TOO_LARGE' })
    await expect(pictures.validateImage({ data: jpeg(1200, 1200), mediaType: 'image/jpeg' })).resolves.toBeUndefined()
    expect(pictures.count).toBe(0)
    // The harness's own batch rule still applies on top: count and declared type.
    await expect(pictures.saveImages(Array.from({ length: 4 }, (_, i) => ({ data: jpeg(10, 10, i), mediaType: 'image/jpeg' as const })))).rejects.toMatchObject({ code: 'TOO_MANY_IMAGES' })
    await expect(pictures.saveImages([{ data: Buffer.from('x'), mediaType: 'image/webp' }])).rejects.toMatchObject({ code: 'UNSUPPORTED_IMAGE_TYPE' })
    expect(pictures.imageLimits.mediaTypes).toEqual(['image/jpeg', 'image/png'])
  })

  it('takes no files at all', async () => {
    const file = { data: Buffer.from('hello'), mediaType: 'text/plain' as const }
    await expect(pictures.prepareFile(file)).rejects.toMatchObject({ code: 'UNSUPPORTED_FILE_TYPE' })
    await expect(pictures.saveFiles([file])).rejects.toMatchObject({ code: 'TOO_MANY_FILES' })
    expect(pictures.fileLimits.maxFilesPerMessage).toBe(0)
  })
})
