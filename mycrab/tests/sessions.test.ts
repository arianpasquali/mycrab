// Tests of the session states in the mycrab mod (Claude Limits v2): what each
// event does to this session's state, the shared store over several sessions, and the
// `sessions` part of the PATCH (schema/sample.json, section sessions_variants).
import { expect, mock, test } from 'claude-code/testing'
import type { On, SessionRateLimit } from 'claude-code'
import { activityOf, asciiText, freeNumber, isLocalAddress, projectFull, sessionList, sessionTitle, shortId } from '../hooks/register'

const OPTIONS = { clock_address: '10.0.0.9', app_name: 'ClaudeLimits' }
const T0 = Date.parse('2026-11-28T20:00:00Z')
const MIN = 60_000
const SID = '7c1e9a52-4f0b-4d3a-9b8e-2f6d1c0a5e77'
const KEY = `sess.${SID}`
const CONTEXT = { window: 1_000_000 } as never
const RESET = '2027-01-15T12:00:00.000Z'

type Call = { url: string; body: any }
type Setup = { chunks?: unknown[]; store?: Record<string, unknown>; id?: () => string; root?: string; hosted?: boolean }

async function setup($: any, on: On, { chunks = [], store, id = () => SID, root = '/Users/x/Documents/home-garden', hosted = false }: Setup = {}) {
  const clock = mock.clock(on, { now: T0 })
  // the plugin's store, kept here so the test can read it
  const data = new Map<string, unknown>(Object.entries(store ?? {}))
  on('store.get', (_, e: any) => ({ value: (data.has(e.key) ? structuredClone(data.get(e.key)) : undefined) as never }))
  on('store.set', (_, e: any) => (data.set(e.key, structuredClone(e.value)), { value: undefined as never }))
  on('store.delete', (_, e: any) => (data.delete(e.key), { value: undefined as never }))
  on('store.keys', () => ({ value: [...data.keys()] as never }))
  const calls: Call[] = []
  on('http.fetch', async (_, e) => {
    calls.push({ url: e.url, body: JSON.parse(String(e.init?.body ?? '{}')) })
    return { value: { status: 200, ok: true, headers: {}, text: '' } }
  })
  on('session.info', () => ({ value: { isHosted: hosted } as never }))
  on('session.usage', () => ({ value: { startedAt: T0, context: CONTEXT, rateLimits: [] } as never }))
  on('session.id', () => ({ value: id() as never }))
  on('session.root', () => ({ value: root as never }))
  on('command.register', () => ({ value: undefined as never }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.measure', (_, e) => ({ changed: e.changed }))
  on('session.end', () => ({ sessionId: SID }) as never)
  on('turn.start', () => ({ turnId: 't1' }) as never)
  on('turn.complete', () => ({ text: '' }) as never)
  on('turn.step', async function* (_, e: any) {
    for (const chunk of chunks) yield chunk as never
    return { turnId: e.turnId, index: e.index, answer: "", toolUses: [] } as never
  })
  for (const name of ['PermissionRequest', 'PermissionDenied', 'PostToolUse', 'PostToolUseFailure', 'Notification', 'StopFailure', 'UserPromptSubmit', 'SessionStart'] as const)
    on(`classic.${name}` as 'classic.Notification', () => ({}) as never)
  await $.session.start({ cwd: '/', surface: 'desktop' })
  await clock.settle()
  const read = async (key: string) => data.get(key)
  // a write of another process that dropped a key
  const drop = (key: string) => data.delete(key)
  return { clock, calls, store: read, drop }
}

const turnStart = ($: any, agentId?: string) =>
  $.turn.start({ text: 'hi', turnId: 't1', ...(agentId === undefined ? {} : { agentId }) })
const turnEnd = ($: any, reason = 'answer', agentId?: string) =>
  $.turn.complete({
    answer: '', durationMs: 1, isAborted: reason === 'aborted', turnId: 't1', reason, category: null, explanation: null,
    ...(agentId === undefined ? {} : { agentId }),
  })
const step = async ($: any, agentId?: string) => {
  const it = $.turn.step({ turnId: 't1', index: 1, model: 'test-model', ...(agentId === undefined ? {} : { agentId }) } as never)
  if (it !== null && typeof it === 'object' && Symbol.asyncIterator in it) for await (const _ of it) void _
  else await it
}
const ask = ($: any, tool: string, input: unknown) => $.classic.PermissionRequest({ tool_name: tool, tool_input: input })
const ran = ($: any, tool: string, input: unknown, id = 'u1') =>
  $.classic.PostToolUse({ tool_name: tool, tool_input: input, tool_response: {}, tool_use_id: id })
const sessionsOf = (calls: Call[]) => calls.filter(c => c.body.sessions !== undefined).map(c => c.body.sessions)

test('a turn makes the session work, its end makes it done; the clock gets it after 10 s', { options: OPTIONS }, async ($, on) => {
  const { clock, calls, store } = await setup($, on)
  await turnStart($)
  expect(((await store(KEY)) as any).state).toBe('work')
  await clock.advance(9_000)
  expect(calls.length).toBe(0)
  await clock.advance(2_000)
  expect(calls.length).toBe(1)
  const s = calls[0]!.body.sessions
  expect(Object.keys(calls[0]!.body)).toEqual(['sessions'])
  expect(s.v).toBe(1)
  expect(s.list).toEqual([{ id: shortId(SID), project: 'home-garden', state: 'work', since: Math.floor(T0 / 1000), nr: 1 }])
  expect(s.validUntil - s.sentAt).toBe(12 * 60)
  expect(s.seq).toBe(T0 + 10_000)
  await turnEnd($)
  await clock.advance(11_000)
  expect(sessionsOf(calls).at(-1).list[0].state).toBe('done')
})

test('the raw session id never leaves the Mac, the short id has 6 characters', { options: OPTIONS }, async ($, on) => {
  const { clock, calls } = await setup($, on)
  await turnStart($)
  await clock.advance(11_000)
  expect(JSON.stringify(calls[0]!.body).includes(SID)).toBe(false)
  expect(shortId(SID)).toMatch(/^[0-9a-z]{6}$/)
})

test('a subagent turn changes nothing', { options: OPTIONS }, async ($, on) => {
  const { clock, calls, store } = await setup($, on)
  await turnStart($, 'agent-1')
  await turnEnd($, 'answer', 'agent-1')
  await clock.advance(MIN)
  expect(await store(KEY)).toBe(undefined)
  expect(calls.length).toBe(0)
  await turnStart($)
  await turnStart($, 'agent-1')
  await turnEnd($, 'answer', 'agent-1')
  expect(((await store(KEY)) as any).state).toBe('work')
})

test('a permission dialog makes it wait; once the tool ran it works again', { options: OPTIONS }, async ($, on) => {
  const { clock, calls, store } = await setup($, on)
  await turnStart($)
  await $.classic.PermissionRequest({ tool_name: 'Bash', tool_input: { command: 'date' } })
  expect(((await store(KEY)) as any).state).toBe('wait')
  await clock.advance(11_000)
  expect(sessionsOf(calls).at(-1).list[0].state).toBe('wait')
  await $.classic.PostToolUse({ tool_name: 'Bash', tool_input: { command: 'date' }, tool_response: {}, tool_use_id: 'u1' })
  expect(((await store(KEY)) as any).state).toBe('work')
})

test('a question to the person (AskUserQuestion) is ask; a denial ends it', { options: OPTIONS }, async ($, on) => {
  const { store } = await setup($, on)
  await turnStart($)
  await $.classic.PermissionRequest({ tool_name: 'AskUserQuestion', tool_input: {} })
  expect(((await store(KEY)) as any).state).toBe('ask')
  await $.classic.PermissionDenied({ tool_name: 'AskUserQuestion', tool_input: {}, reason: 'no', tool_use_id: 'u2' })
  expect(((await store(KEY)) as any).state).toBe('work')
})

test('the next request of the main loop ends a wait (a dialog the person denied)', { options: OPTIONS }, async ($, on) => {
  const { store } = await setup($, on)
  await turnStart($)
  await ask($, 'Bash', { command: 'rm x' })
  await step($, 'agent-1')
  expect(((await store(KEY)) as any).state).toBe('wait')
  await step($)
  expect(((await store(KEY)) as any).state).toBe('work')
})

test('two open dialogs: the session waits until both are answered', { options: OPTIONS }, async ($, on) => {
  const { store } = await setup($, on)
  await turnStart($)
  await ask($, 'Bash', { command: 'make a' })
  await ask($, 'Bash', { command: 'make b' })
  await ran($, 'Bash', { command: 'make a' })
  expect(((await store(KEY)) as any).state).toBe('wait')
  await ran($, 'Bash', { command: 'make b' }, 'u2')
  expect(((await store(KEY)) as any).state).toBe('work')
})

test('another tool that runs while a dialog is open does not end the wait', { options: OPTIONS }, async ($, on) => {
  const { store } = await setup($, on)
  await turnStart($)
  await ask($, 'Bash', { command: 'deploy' })
  await ran($, 'Read', { file_path: '/a' })
  await $.classic.PostToolUseFailure({ tool_name: 'Grep', tool_input: { pattern: 'x' }, tool_use_id: 'u3', error: 'no' })
  expect(((await store(KEY)) as any).state).toBe('wait')
  await $.classic.PostToolUseFailure({ tool_name: 'Bash', tool_input: { command: 'deploy' }, tool_use_id: 'u4', error: 'failed' })
  expect(((await store(KEY)) as any).state).toBe('work')
})

test('a turn aborted with Esc, refused or ending in an error is fail; an idle notification keeps it', { options: OPTIONS }, async ($, on) => {
  const { store } = await setup($, on)
  for (const reason of ['aborted', 'refusal', 'error']) {
    await turnStart($)
    await turnEnd($, reason)
    expect(((await store(KEY)) as any).state).toBe('fail')
  }
  await $.classic.Notification({ message: 'Claude is waiting for your input', notification_type: 'idle_prompt' })
  expect(((await store(KEY)) as any).state).toBe('fail')
  await turnStart($)
  await turnEnd($)
  expect(((await store(KEY)) as any).state).toBe('done')
})

test('an API error of the main loop (StopFailure) is fail, one of a subagent is not', { options: OPTIONS }, async ($, on) => {
  const { store } = await setup($, on)
  await turnStart($)
  await $.classic.StopFailure({ error: 'rate_limit', agent_id: 'a1' } as never)
  expect(((await store(KEY)) as any).state).toBe('work')
  await $.classic.StopFailure({ error: 'overloaded' } as never)
  expect(((await store(KEY)) as any).state).toBe('fail')
})

test('a question or a plan to approve is ask, a permission dialog wins over it', { options: OPTIONS }, async ($, on) => {
  const { store } = await setup($, on)
  await turnStart($)
  await ask($, 'AskUserQuestion', { questions: [] })
  expect(((await store(KEY)) as any).state).toBe('ask')
  await ask($, 'Bash', { command: 'deploy' })
  expect(((await store(KEY)) as any).state).toBe('wait')
  await ran($, 'Bash', { command: 'deploy' })
  expect(((await store(KEY)) as any).state).toBe('ask')
  await ran($, 'AskUserQuestion', { questions: [] }, 'u2')
  expect(((await store(KEY)) as any).state).toBe('work')
  await ask($, 'ExitPlanMode', { plan: 'x' })
  expect(((await store(KEY)) as any).state).toBe('ask')
  await step($)
  expect(((await store(KEY)) as any).state).toBe('work')
})

test('the session title comes with a prompt, changes are sent, the first prompt may have none', { options: OPTIONS }, async ($, on) => {
  const { clock, calls, store } = await setup($, on)
  await $.classic.UserPromptSubmit({ prompt: 'hi' } as never)
  await turnStart($)
  await clock.advance(11_000)
  expect(calls.at(-1)!.body.sessions.list[0].title).toBe(undefined)
  await turnEnd($)
  await $.classic.UserPromptSubmit({ prompt: 'next', session_title: 'Fix the gärten import 🙂' } as never)
  expect(((await store(KEY)) as any).title).toBe('Fix the gaerten import')
  await clock.advance(11_000)
  expect(calls.at(-1)!.body.sessions.list[0].title).toBe('Fix the gaerten import')
  const before = calls.length
  await $.classic.UserPromptSubmit({ prompt: 'again', session_title: 'Fix the gärten import 🙂' } as never)
  await clock.advance(11_000)
  expect(calls.length).toBe(before)
})

test('two sessions keep separate keys and both reach the clock, waiting first', { options: OPTIONS }, async ($, on) => {
  const other = { id: 'abc123', state: 'wait', since: Math.floor(T0 / 1000) - 30, seen: T0 - 20_000 }
  const { clock, calls, store } = await setup($, on, { store: { 'sess.other-session': other } })
  await turnStart($)
  await clock.advance(11_000)
  expect(await store('sess.other-session')).toEqual(other)
  expect(sessionsOf(calls).at(-1).list.map((e: any) => e.state)).toEqual(['wait', 'work'])
})

test('an entry not seen for more than 3 minutes is left out', { options: OPTIONS }, async ($, on) => {
  const old = { id: 'abc123', state: 'work', since: Math.floor(T0 / 1000) - 600, seen: T0 - 3 * MIN - 1_000 }
  const { clock, calls } = await setup($, on, { store: { 'sess.gone': old } })
  await turnStart($)
  await clock.advance(11_000)
  expect(sessionsOf(calls).at(-1).list.length).toBe(1)
})

test('a long idle session stays on the list and its list is resent every 5 minutes', { options: OPTIONS }, async ($, on) => {
  const { clock, calls } = await setup($, on)
  await turnStart($)
  await turnEnd($)
  await clock.advance(11_000)
  const before = sessionsOf(calls).length
  await clock.advance(30 * MIN)
  const lists = sessionsOf(calls)
  expect(lists.length - before >= 5).toBe(true)
  expect(lists.at(-1).list).toEqual([{ id: shortId(SID), project: 'home-garden', state: 'done', since: Math.floor(T0 / 1000), nr: 1 }])
})

test('at most one PATCH per 10 s over all sessions', { options: OPTIONS }, async ($, on) => {
  // another session patched the clock 4 s before this one is due
  const { clock, calls } = await setup($, on, { store: { 'lastPatch.v2': T0 + 7_000 } })
  await turnStart($)
  await clock.advance(11_000)
  expect(calls.length).toBe(0)
  await clock.advance(6_500)
  expect(calls.length).toBe(1)
})

test('sessions go out without limits (no plan window known yet)', { options: OPTIONS }, async ($, on) => {
  const { clock, calls } = await setup($, on)
  await turnStart($)
  await clock.advance(11_000)
  expect(calls[0]!.body.limits).toBe(undefined)
  expect(calls[0]!.body.sessions.list.length).toBe(1)
})

test('a send that is due takes along what else changed', { options: OPTIONS }, async ($, on) => {
  const { clock, calls } = await setup($, on)
  const week: SessionRateLimit[] = [{ kind: 'seven_day', percentUsed: 40, resetsAt: RESET }]
  await $.session.measure({ context: CONTEXT, rateLimits: week, changed: ['rateLimits'] })
  await turnStart($)
  await clock.advance(11_000)
  expect(calls.length).toBe(1)
  expect(Object.keys(calls[0]!.body).sort()).toEqual(['limits', 'sessions'])
  await clock.advance(25_000)
  expect(calls.length).toBe(1)
})

test('the project name always goes out, as the folder is written', { options: OPTIONS }, async ($, on) => {
  const { clock, calls } = await setup($, on, { root: '/Users/x/Documents/Mein Hühner-Projekt/' })
  await turnStart($)
  await clock.advance(11_000)
  expect(calls[0]!.body.sessions.list[0].project).toBe('Mein Huehner-Projekt')
})

test('session end removes the entry and tells the clock at once', { options: OPTIONS }, async ($, on) => {
  const { clock, calls, store } = await setup($, on)
  await turnStart($)
  await clock.advance(11_000)
  expect(calls.length).toBe(1)
  await clock.advance(2_000)
  await $.session.end({ reason: 'clear', sessionId: SID } as never)
  expect(((await store(KEY)) as any).ended).toBe(true)
  expect(calls.length).toBe(2)
  expect(calls[1]!.body.sessions.list).toEqual([])
})

test('/clear gives a new id: the old entry goes, the new one comes with the next turn', { options: OPTIONS }, async ($, on) => {
  let id = SID
  const { clock, store } = await setup($, on, { id: () => id })
  await turnStart($)
  id = 'new-session-id'
  await clock.advance(MIN + 1_000)
  expect(((await store(KEY)) as any).ended).toBe(true)
  await turnStart($)
  expect(((await store('sess.new-session-id')) as any).state).toBe('work')
})

test('a hosted session lists nothing', { options: OPTIONS }, async ($, on) => {
  const { clock, calls, store } = await setup($, on, { hosted: true })
  await turnStart($)
  await clock.advance(MIN)
  expect(await store(KEY)).toBe(undefined)
  expect(calls.length).toBe(0)
})

test('project names and titles: exact case, umlauts written out, printable ASCII, cut', () => {
  expect(projectFull('/a/pixel-clock-02')).toBe('pixel-clock-02')
  expect(projectFull('/a/Über_Mich/')).toBe('Ueber_Mich')
  expect(projectFull('/a/Café')).toBe('Cafe')
  expect(projectFull('/a/' + 'x'.repeat(50))).toBe('x'.repeat(40))
  expect(projectFull('/')).toBe(undefined)
  expect(sessionTitle('  Plan  the   new\tpage ✨ ')).toBe('Plan the new page')
  expect(sessionTitle('y'.repeat(70))).toBe('y'.repeat(60))
  expect(sessionTitle(42)).toBe(undefined)
  expect(asciiText('🙂', 10)).toBe(undefined)
})

test('the list: at most 5, waiting before working before done, newest first', () => {
  const e = (id: string, state: 'work' | 'wait' | 'done', since: number) => ({ id, state, since, seen: T0 })
  const list = sessionList([e('a', 'done', 9), e('b', 'work', 1), e('c', 'wait', 2), e('d', 'work', 5), e('f', 'done', 3), e('g', 'wait', 1)], T0)
  expect(list.map(x => x.id)).toEqual(['c', 'g', 'd', 'b', 'a'])
})

test('a key another process dropped: the other session stays on the list, an ended one goes', { options: OPTIONS }, async ($, on) => {
  const other = { id: 'abc123', state: 'work', since: Math.floor(T0 / 1000) - 30, seen: T0 - 10_000, nr: 2 }
  const { clock, calls, drop } = await setup($, on, { store: { 'sess.other-session': other } })
  await turnStart($)
  await clock.advance(11_000)
  expect(sessionsOf(calls).at(-1).list.length).toBe(2)
  drop('sess.other-session')
  await turnEnd($)
  await clock.advance(11_000)
  expect(sessionsOf(calls).at(-1).list.map((e: any) => e.id).sort()).toEqual(['abc123', shortId(SID)].sort())
  await clock.advance(3 * MIN)
  expect(sessionsOf(calls).at(-1).list.map((e: any) => e.id)).toEqual([shortId(SID)])
})

test('the own key, dropped by another process, is written again within a minute', { options: OPTIONS }, async ($, on) => {
  const { clock, store, drop } = await setup($, on)
  await turnStart($)
  drop(KEY)
  await clock.advance(MIN + 1_000)
  expect(((await store(KEY)) as any).state).toBe('work')
  expect(((await store(KEY)) as any).nr).toBe(1)
})

test('session numbers: the lowest free one, kept when the state changes', { options: OPTIONS }, async ($, on) => {
  const other = { id: 'abc123', state: 'done', since: Math.floor(T0 / 1000) - 30, seen: T0 - 10_000, nr: 1 }
  const { store } = await setup($, on, { store: { 'sess.other-session': other } })
  await turnStart($)
  expect(((await store(KEY)) as any).nr).toBe(2)
  await turnEnd($)
  await turnStart($)
  expect(((await store(KEY)) as any).nr).toBe(2)
})

test('freeNumber skips the numbers of alive sessions only', () => {
  const e = (id: string, nr: number, seen = T0, ended = false) => ({ id, nr, seen, ended, state: 'work' as const, since: 0 })
  expect(freeNumber([e('a', 1), e('b', 2)], T0, 'me')).toBe(3)
  expect(freeNumber([e('a', 1), e('b', 2, T0 - 4 * MIN)], T0, 'me')).toBe(2)
  expect(freeNumber([e('a', 1, T0, true)], T0, 'me')).toBe(1)
  expect(freeNumber([e('me', 1)], T0, 'me')).toBe(1)
})

const CHUNKS = [
  { kind: 'thinking', index: 0, text: 'a secret thought' },
  { kind: 'thinking', index: 0, text: 'another' },
  { kind: 'tool', index: 1, id: 't', name: 'Read' },
  { kind: 'input', index: 1, json: '{"file_path":"/secret"}' },
]
const activities = (calls: Call[]) => calls.filter(c => c.body.activity !== undefined).map(c => c.body.activity)

test('the bridge hears each activity once and never the content', { options: { ...OPTIONS, clock_address: '127.0.0.1:8787' } }, async ($, on) => {
  const { clock, calls } = await setup($, on, { chunks: CHUNKS })
  await turnStart($)
  await step($)
  await step($, 'agent-1')
  await clock.advance(10)
  expect(activities(calls).map(a => a.kind)).toEqual(['other', 'think', 'read'])
  expect(Object.keys(activities(calls)[0])).toEqual(['id', 'kind', 'at'])
  expect(JSON.stringify(calls).includes('secret')).toBe(false)
  await clock.advance(1_500)
  expect(sessionsOf(calls).length).toBe(1)
})

test('the answer passes the hook unchanged', { options: { ...OPTIONS, clock_address: '127.0.0.1:8787' } }, async ($, on) => {
  await setup($, on, { chunks: CHUNKS })
  const seen: unknown[] = []
  const stream = $.turn.step({ turnId: 't1', index: 1, model: 'test-model' } as never)
  let item = await stream.next()
  for (; item.done !== true; item = await stream.next()) seen.push(item.value)
  expect(seen).toEqual(CHUNKS)
  expect(item.value.turnId).toBe('t1')
})

test('a clock on the network gets no activity', { options: OPTIONS }, async ($, on) => {
  const { clock, calls } = await setup($, on, { chunks: CHUNKS })
  await turnStart($)
  await step($)
  await clock.advance(MIN)
  expect(activities(calls)).toEqual([])
})

test('only this computer counts as local, and tools map to their scene', async () => {
  expect(['127.0.0.1', '127.0.0.1:8787', 'localhost:1'].every(isLocalAddress)).toBe(true)
  expect(['127.0.0.1.evil.com', 'localhost@10.0.0.9', '10.0.0.9', ''].some(isLocalAddress)).toBe(false)
  const kinds = ['Read', 'Grep', 'Edit', 'Bash', 'WebSearch', 'Agent', 'mcp__x__y'].map(name => activityOf({ kind: 'tool', name }))
  expect(kinds).toEqual(['read', 'search', 'edit', 'run', 'web', 'delegate', 'other'])
  expect(activityOf({ kind: 'input' })).toBe(undefined)
})
