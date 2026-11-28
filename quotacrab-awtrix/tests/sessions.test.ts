// Tests of the session states in the quotacrab-awtrix mod (Claude Limits v2): what each
// event does to this session's state, the shared store over several sessions, and the
// `sessions` part of the PATCH (schema/sample.json, section sessions_variants).
import { expect, mock, test } from 'claude-code/testing'
import type { On, SessionRateLimit } from 'claude-code'
import { projectName, sessionList, shortId } from '../hooks/register'

const OPTIONS = { clock_address: '10.0.0.9', app_name: 'ClaudeLimits' }
const NAMES = { ...OPTIONS, project_names: true }
const T0 = Date.parse('2026-11-28T20:00:00Z')
const MIN = 60_000
const SID = '7c1e9a52-4f0b-4d3a-9b8e-2f6d1c0a5e77'
const KEY = `sess.${SID}`
const CONTEXT = { window: 1_000_000 } as never
const RESET = '2026-12-03T09:00:00.000Z'

type Call = { url: string; body: any }
type Setup = { store?: Record<string, unknown>; id?: () => string; root?: string; hosted?: boolean }

async function setup($: any, on: On, { store, id = () => SID, root = '/Users/x/Documents/home-garden', hosted = false }: Setup = {}) {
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
  on('tool.check', () => ({ decision: 'allow' }) as never)
  for (const name of ['PermissionRequest', 'PermissionDenied', 'PostToolUse', 'Notification'] as const)
    on(`classic.${name}` as 'classic.Notification', () => ({}) as never)
  await $.session.start({ cwd: '/', surface: 'desktop' })
  await clock.settle()
  const read = async (key: string) => data.get(key)
  return { clock, calls, store: read }
}

const turnStart = ($: any, agentId?: string) =>
  $.turn.start({ text: 'hi', turnId: 't1', ...(agentId === undefined ? {} : { agentId }) })
const turnEnd = ($: any, reason = 'answer', agentId?: string) =>
  $.turn.complete({
    answer: '', durationMs: 1, isAborted: reason === 'aborted', turnId: 't1', reason, category: null, explanation: null,
    ...(agentId === undefined ? {} : { agentId }),
  })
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
  expect(s.list).toEqual([{ id: shortId(SID), state: 'work', since: Math.floor(T0 / 1000) }])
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

test('a question to the person (AskUserQuestion) waits too; a denial ends the wait', { options: OPTIONS }, async ($, on) => {
  const { store } = await setup($, on)
  await turnStart($)
  await $.classic.PermissionRequest({ tool_name: 'AskUserQuestion', tool_input: {} })
  expect(((await store(KEY)) as any).state).toBe('wait')
  await $.classic.PermissionDenied({ tool_name: 'AskUserQuestion', tool_input: {}, reason: 'no', tool_use_id: 'u2' })
  expect(((await store(KEY)) as any).state).toBe('work')
})

test('the next permission check after a wait means it works again', { options: OPTIONS }, async ($, on) => {
  const { store } = await setup($, on)
  await turnStart($)
  await $.classic.PermissionRequest({ tool_name: 'Bash', tool_input: { command: 'rm x' } })
  await $.tool.check({ tool: 'Read', input: { file_path: '/a' } })
  expect(((await store(KEY)) as any).state).toBe('work')
})

test('an aborted turn ends as done; a later idle notification keeps it done', { options: OPTIONS }, async ($, on) => {
  const { store } = await setup($, on)
  await turnStart($)
  await turnEnd($, 'aborted')
  expect(((await store(KEY)) as any).state).toBe('done')
  await $.classic.Notification({ message: 'Claude is waiting for your input', notification_type: 'idle_prompt' })
  expect(((await store(KEY)) as any).state).toBe('done')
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
  expect(lists.at(-1).list).toEqual([{ id: shortId(SID), state: 'done', since: Math.floor(T0 / 1000) }])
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

test('project names only with the setting on', { options: OPTIONS }, async ($, on) => {
  const { clock, calls } = await setup($, on)
  await turnStart($)
  await clock.advance(11_000)
  expect(calls[0]!.body.sessions.list[0].name).toBe(undefined)
})

test('with project names on, the name is short ASCII capitals', { options: NAMES }, async ($, on) => {
  const { clock, calls } = await setup($, on)
  await turnStart($)
  await clock.advance(11_000)
  expect(calls[0]!.body.sessions.list[0].name).toBe('GARDEN')
})

test('session end removes the entry and tells the clock at once', { options: OPTIONS }, async ($, on) => {
  const { clock, calls, store } = await setup($, on)
  await turnStart($)
  await clock.advance(11_000)
  expect(calls.length).toBe(1)
  await clock.advance(2_000)
  await $.session.end({ reason: 'clear', sessionId: SID } as never)
  expect(await store(KEY)).toBe(undefined)
  expect(calls.length).toBe(2)
  expect(calls[1]!.body.sessions.list).toEqual([])
})

test('/clear gives a new id: the old entry goes, the new one comes with the next turn', { options: OPTIONS }, async ($, on) => {
  let id = SID
  const { clock, store } = await setup($, on, { id: () => id })
  await turnStart($)
  id = 'new-session-id'
  await clock.advance(MIN + 1_000)
  expect(await store(KEY)).toBe(undefined)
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

test('project names: rules for length, umlauts and separators', () => {
  expect(projectName('/a/home-garden')).toBe('GARDEN')
  expect(projectName('/a/my-weather-station')).toBe('STATION')
  expect(projectName('/a/Hühnerstall')).toBe('HUEHNER')
  expect(projectName('/a/web')).toBe('WEB')
  expect(projectName('/a/über_mich/')).toBe('MICH')
  expect(projectName('/')).toBe(undefined)
})

test('the list: at most 5, waiting before working before done, newest first', () => {
  const e = (id: string, state: 'work' | 'wait' | 'done', since: number) => ({ id, state, since, seen: T0 })
  const list = sessionList([e('a', 'done', 9), e('b', 'work', 1), e('c', 'wait', 2), e('d', 'work', 5), e('f', 'done', 3), e('g', 'wait', 1)], T0)
  expect(list.map(x => x.id)).toEqual(['c', 'g', 'd', 'b', 'a'])
})
