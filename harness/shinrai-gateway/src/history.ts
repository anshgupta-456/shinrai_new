/**
 * Turn Core's explicit conversation history into a harness session seed, so a
 * fresh agent sees the earlier exchange as real user and assistant turns
 * rather than as pasted text.
 *
 * @module @shristyverse/snh-shinrai-gateway/history
 */

import { createAssistantMessage, createUserMessage } from '@shristyverse/snh-llm'
import type { SessionEvent } from '@shristyverse/snh-session'

/** One prior message as Core sends it on `conversation_history`. */
export interface HistoryMessage {
  readonly role: 'user' | 'assistant'
  readonly content: string
}

/** Upper bound on seeded exchanges; older ones are dropped (Core already summarises long chats). */
export const MAX_SEED_EXCHANGES = 40

/**
 * Validate the untrusted `conversation_history` field from the run body.
 * @param raw - the field as received.
 * @returns the well-formed messages, in order; anything else is dropped.
 */
export function parseHistory(raw: unknown): HistoryMessage[] {
  if (!Array.isArray(raw)) return []
  const out: HistoryMessage[] = []
  for (const item of raw) {
    if (typeof item !== 'object' || item === null) continue
    const { role, content } = item as Record<string, unknown>
    if ((role === 'user' || role === 'assistant') && typeof content === 'string' && content.trim() !== '') {
      out.push({ role, content })
    }
  }
  return out
}

/**
 * Pair the history into completed exchanges. Consecutive messages of one role
 * are joined, a leading assistant message and a trailing unanswered user
 * message are dropped (the current message rides the prompt itself).
 */
export function toExchanges(history: readonly HistoryMessage[]): [string, string][] {
  const merged: HistoryMessage[] = []
  for (const message of history) {
    const last = merged.at(-1)
    if (last !== undefined && last.role === message.role) {
      merged[merged.length - 1] = { role: last.role, content: `${last.content}\n\n${message.content}` }
    } else {
      merged.push(message)
    }
  }
  while (merged.length > 0 && merged[0]!.role === 'assistant') merged.shift()
  const exchanges: [string, string][] = []
  for (let i = 0; i + 1 < merged.length; i += 2) {
    exchanges.push([merged[i]!.content, merged[i + 1]!.content])
  }
  return exchanges.slice(-MAX_SEED_EXCHANGES)
}

/**
 * Characters of earlier conversation a run may replay. Deliberately conservative: about three characters
 * a token, and under half the model's window, so the tool schemas, the tool results and the answer keep
 * the rest. A conversation that does not fit would otherwise fail the run at the model server.
 * @param contextWindow - the model's window in tokens.
 * @param fixedChars - characters already spoken for (the instructions and the new message).
 * @returns the budget in characters, never negative.
 */
export function historyBudgetChars(contextWindow: number, fixedChars: number): number {
  return Math.max(0, Math.floor(contextWindow * 3 * 0.45) - fixedChars)
}

/**
 * Keep the newest exchanges that fit a character budget; the oldest go first.
 * @param exchanges - completed exchanges, oldest first.
 * @param maxChars - the budget from {@link historyBudgetChars}.
 * @returns the kept exchanges in order, and how many were dropped.
 */
export function fitExchanges(exchanges: readonly [string, string][], maxChars: number): { kept: [string, string][]; dropped: number } {
  const kept: [string, string][] = []
  let used = 0
  for (let i = exchanges.length - 1; i >= 0; i -= 1) {
    const size = exchanges[i]![0].length + exchanges[i]![1].length
    if (used + size > maxChars) break
    used += size
    kept.unshift(exchanges[i]!)
  }
  return { kept, dropped: exchanges.length - kept.length }
}

/**
 * Build a balanced, completed-turn seed: one turn per exchange.
 * @param history - Core's prior messages (excluding the current one).
 * @param provider - provider route recorded on seeded assistant messages.
 * @param model - model id recorded on seeded assistant messages.
 * @param now - timestamp for every seeded event.
 * @returns the seed events, contiguous from seq 0.
 */
export function historySeed(history: readonly HistoryMessage[], provider: string, model: string, now: number = Date.now()): SessionEvent[] {
  return exchangeSeed(toExchanges(history), provider, model, now)
}

/**
 * Build the seed from already-paired exchanges.
 * @param exchanges - completed exchanges, oldest first.
 * @param provider - provider route recorded on seeded assistant messages.
 * @param model - model id recorded on seeded assistant messages.
 * @param now - timestamp for every seeded event.
 * @returns the seed events, contiguous from seq 0.
 */
export function exchangeSeed(exchanges: readonly [string, string][], provider: string, model: string, now: number = Date.now()): SessionEvent[] {
  const events: Record<string, unknown>[] = []
  const push = (type: string, data: unknown, surface = false): void => {
    events.push({ type, seq: events.length, time: now, data, ...(surface ? { surfaceOp: 'append' } : {}) })
  }
  let turn = 0
  for (const [user, assistant] of exchanges) {
    turn += 1
    push('turn/start', { turn })
    push('user/message', createUserMessage({ content: [{ type: 'text', text: user }], source: { kind: 'user' } }), true)
    push('step/start', { turn, step: 1 })
    push('assistant/message', {
      turn,
      step: 1,
      message: createAssistantMessage({ content: [{ type: 'text', text: assistant }], source: { provider, model } }),
    }, true)
    push('step/end', { turn, step: 1 })
    push('turn/end', { turn, reason: { kind: 'completed' } })
  }
  return events as unknown as SessionEvent[]
}
