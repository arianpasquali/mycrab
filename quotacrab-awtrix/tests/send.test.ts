// Tests of the quotacrab-awtrix mod (Claude Limits). The payload format is the one of
// schema/sample.json: {"limits": {v, measuredAt, sentAt, validUntil, windows}}.
import { expect, mock, test } from 'claude-code/testing'
import type { On, SessionRateLimit } from 'claude-code'

const OPTIONS = { clock_address: '10.0.0.9', app_name: 'ClaudeLimits' }
const T0 = Date.parse('2026-11-28T20:00:00Z')
const MIN = 60_000
const RESET = '2027-01-15T12:00:00.000Z'
const RESET_S = Math.floor(Date.parse(RESET) / 1000)
const CONTEXT = { window: 1_000_000 } as never

type Call = { url: string; method?: string; body: any }

function week(pct: number, resetsAt = RESET): SessionRateLimit[] {
  return [{ kind: 'seven_day', percentUsed: pct, resetsAt }]
}

type Setup = {
  status?: number
  hosted?: boolean
  store?: Record<string, unknown>
  usage?: SessionRateLimit[]
  hang?: boolean
}

// Stands in for the engine: clock, store, session info and usage, the clock's answers.
async function setup($: any, on: On, { status = 200, hosted = false, store, usage = [], hang = false }: Setup = {}) {
  const clock = mock.clock(on, { now: T0 })
  mock.store(on, store)
  const calls: Call[] = []
  let answer = status
  on('http.fetch', async (_, e) => {
    calls.push({ url: e.url, method: e.init?.method, body: JSON.parse(String(e.init?.body ?? '{}')) })
    if (hang) await clock.sleep(60 * MIN)
    const headers: Record<string, string> = answer === 503 ? { 'retry-after': '2' } : {}
    return { value: { status: answer, ok: answer >= 200 && answer < 300, headers, text: '' } }
  })
  on('session.info', () => ({ value: { isHosted: hosted } as never }))
  on('session.usage', () => ({ value: { startedAt: T0, context: CONTEXT, rateLimits: usage } as never }))
  on('command.register', () => ({ value: undefined as never }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.measure', (_, e) => ({ changed: e.changed }))
  await $.session.start({ cwd: '/', surface: 'desktop' })
  await clock.settle()
  return { clock, calls, setStatus: (s: number) => (answer = s) }
}

async function measure($: any, rateLimits: SessionRateLimit[], changed: string[] = ['rateLimits']) {
  await $.session.measure({ context: CONTEXT, rateLimits, changed })
}

test('a change is sent once after the debounce, in the format of schema/sample.json', { options: OPTIONS }, async ($, on) => {
  const { clock, calls } = await setup($, on)
  await measure($, week(31))
  await clock.advance(29_000)
  expect(calls.length).toBe(0)
  await clock.advance(2_000)
  expect(calls.length).toBe(1)
  expect(calls[0]!.url).toBe('http://10.0.0.9/api/v1/apps/ClaudeLimits/data')
  expect(calls[0]!.method).toBe('PATCH')
  const limits = calls[0]!.body.limits
  expect(Object.keys(calls[0]!.body)).toEqual(['limits'])
  expect(limits.v).toBe(1)
  expect(limits.windows).toEqual({ seven_day: { pct: 31, resetsAt: RESET_S } })
  expect(limits.validUntil - limits.sentAt).toBe(25 * 60)
  expect(limits.measuredAt <= limits.sentAt).toBe(true)
})

test('a reading that only moved the context sends nothing new', { options: OPTIONS }, async ($, on) => {
  const { clock, calls } = await setup($, on)
  await measure($, week(31))
  await clock.advance(31_000)
  expect(calls.length).toBe(1)
  await measure($, week(31), ['context'])
  await clock.advance(31_000)
  expect(calls.length).toBe(1)
})

test('crossing a stage border is sent even when the rounded percent stays the same', { options: OPTIONS }, async ($, on) => {
  const { clock, calls } = await setup($, on)
  await measure($, week(24.6))
  await clock.advance(31_000)
  await measure($, week(25.2))
  await clock.advance(31_000)
  expect(calls.length).toBe(2)
  expect(calls[1]!.body.limits.windows.seven_day.pct).toBe(25.2)
})

test('empty rateLimits with a fresh measurement in the store: the heartbeat sends the stored one', {
  options: OPTIONS,
}, async ($, on) => {
  const stored = { 'measurement.v1': { measuredAt: Math.floor(T0 / 1000) - 60, windows: { seven_day: { pct: 34, resetsAt: RESET_S } } } }
  const { clock, calls } = await setup($, on, { store: stored })
  await measure($, [], ['context'])
  await clock.advance(MIN + 1_000)
  expect(calls.length).toBe(1)
  expect(calls[0]!.body.limits.windows.seven_day.pct).toBe(34)
})

test('a window whose reset has passed is not sent; one missing before its reset is kept', { options: OPTIONS }, async ($, on) => {
  const { clock, calls } = await setup($, on)
  await $.session.measure({
    context: CONTEXT,
    rateLimits: [
      { kind: 'five_hour', percentUsed: 88, resetsAt: new Date(T0 - MIN).toISOString() },
      { kind: 'seven_day', percentUsed: 33, resetsAt: RESET },
      { kind: 'spend_limit', percentUsed: 5 },
    ],
    changed: ['rateLimits'],
  })
  await clock.advance(31_000)
  expect(calls[0]!.body.limits.windows).toEqual({ seven_day: { pct: 33, resetsAt: RESET_S } })
  // five_hour with a reset ahead, then missing for a moment: still sent
  await $.session.measure({
    context: CONTEXT,
    rateLimits: [
      { kind: 'five_hour', percentUsed: 12, resetsAt: new Date(T0 + 4 * 60 * MIN).toISOString() },
      { kind: 'seven_day', percentUsed: 34, resetsAt: RESET },
    ],
    changed: ['rateLimits'],
  })
  await clock.advance(31_000)
  await measure($, week(35))
  await clock.advance(31_000)
  expect(Object.keys(calls[2]!.body.limits.windows).sort()).toEqual(['five_hour', 'seven_day'])
})

test('an older measurement than the one last sent is never sent', { options: OPTIONS }, async ($, on) => {
  const nowS = Math.floor(T0 / 1000)
  const stored = {
    'measurement.v1': { measuredAt: nowS - 600, windows: { seven_day: { pct: 30, resetsAt: RESET_S } } },
    'sent.v1': { at: T0 - 11 * MIN, fingerprint: 'seven_day:45:x:2', measuredAt: nowS - 60 },
  }
  const { clock, calls } = await setup($, on, { store: stored })
  await clock.advance(2 * MIN)
  expect(calls.length).toBe(0)
})

test('heartbeat: sent 10 minutes after the last send, not before', { options: OPTIONS }, async ($, on) => {
  const { clock, calls } = await setup($, on)
  await measure($, week(31))
  await clock.advance(31_000)
  expect(calls.length).toBe(1)
  await clock.advance(8 * MIN)
  expect(calls.length).toBe(1)
  await clock.advance(3 * MIN)
  expect(calls.length).toBe(2)
  expect(calls[1]!.body.limits.windows.seven_day.pct).toBe(31)
})

test('heartbeat skips when another session sent less than 10 minutes ago', { options: OPTIONS }, async ($, on) => {
  const nowS = Math.floor(T0 / 1000)
  const stored = {
    'measurement.v1': { measuredAt: nowS, windows: { seven_day: { pct: 31, resetsAt: RESET_S } } },
    'sent.v1': { at: T0 - 5 * MIN, fingerprint: `seven_day:31:${Math.floor(RESET_S / 60)}:2`, measuredAt: nowS },
  }
  const { clock, calls } = await setup($, on, { store: stored })
  await clock.advance(4 * MIN)
  expect(calls.length).toBe(0)
  await clock.advance(2 * MIN)
  expect(calls.length).toBe(1)
})

for (const status of [401, 404, 415, 503]) {
  test(`a ${status} from the clock stays out of the chat`, { options: OPTIONS }, async ($, on) => {
    const toasts: string[] = []
    on('ui.toast', (_, e) => {
      toasts.push(String((e as any).text ?? e))
      return { value: undefined as never }
    })
    const session = mock.session(on)
    const { clock, calls } = await setup($, on, { status })
    await measure($, week(31))
    await clock.advance(31_000)
    await clock.advance(5_000)
    expect(calls.length >= 1).toBe(true)
    if (status === 503) expect(calls.length).toBe(2) // retried once after Retry-After: 2
    else expect(calls.length).toBe(1) // permanent errors are not retried
    expect(toasts).toEqual([])
    expect(session.appended().length).toBe(0)
  })
}

test('a timeout stays out of the chat and is retried after 30 s', { options: OPTIONS }, async ($, on) => {
  const session = mock.session(on)
  const { clock, calls } = await setup($, on, { hang: true })
  await measure($, week(31))
  await clock.advance(31_000)
  expect(calls.length).toBe(1)
  await clock.advance(10_000 + 31_000)
  expect(calls.length).toBe(2)
  expect(session.appended().length).toBe(0)
})

test('after a failed send an unchanged reading sends again', { options: OPTIONS }, async ($, on) => {
  const { clock, calls, setStatus } = await setup($, on, { status: 500 })
  await measure($, week(31))
  await clock.advance(31_000)
  expect(calls.length).toBe(1)
  setStatus(200)
  await measure($, week(31), ['context'])
  await clock.advance(31_000)
  expect(calls.length).toBe(2)
})

test('without a clock address nothing is sent', { options: { app_name: 'ClaudeLimits' } }, async ($, on) => {
  const { clock, calls } = await setup($, on)
  await measure($, week(31))
  await clock.advance(15 * MIN)
  expect(calls.length).toBe(0)
})

test('a hosted session sends nothing', { options: OPTIONS }, async ($, on) => {
  const { clock, calls } = await setup($, on, { hosted: true })
  await measure($, week(31))
  await clock.advance(15 * MIN)
  expect(calls.length).toBe(0)
})

test('options from the settings are used', { options: { clock_address: 'awtrix.local', app_name: 'Claude-Limits' } }, async ($, on) => {
  const { clock, calls } = await setup($, on)
  await measure($, week(31))
  await clock.advance(31_000)
  expect(calls[0]!.url).toBe('http://awtrix.local/api/v1/apps/Claude-Limits/data')
})

test('the status command reports address, last send and the reported windows', { options: OPTIONS }, async ($, on) => {
  const { clock } = await setup($, on, { usage: week(31) })
  await clock.advance(31_000)
  const result = await $.command.run({ command: 'clock-limits-status', args: '' } as never)
  expect(String(result.text)).toContain('Clock: 10.0.0.9, app ClaudeLimits')
  expect(String(result.text)).toContain('Last successful send: 2026-11-28T20:00:30')
  expect(String(result.text)).toContain('seven_day')
})

test('a session with an older, lower value never moves the clock back within the same window', { options: OPTIONS }, async ($, on) => {
  const nowS = Math.floor(T0 / 1000)
  const stored = {
    'measurement.v1': { measuredAt: nowS - 120, windows: { seven_day: { pct: 32, resetsAt: RESET_S } } },
    'sent.v1': { at: T0 - 2 * MIN, fingerprint: `seven_day:32:${Math.floor(RESET_S / 60)}:2`, measuredAt: nowS - 120 },
  }
  // A session that was idle reloads and still knows 31 % from its last response.
  const { clock, calls } = await setup($, on, { store: stored, usage: week(31) })
  await clock.advance(31_000)
  await measure($, week(31))
  await clock.advance(31_000)
  expect(calls.length).toBe(0)
  // After the reset a lower value is right again.
  await measure($, week(2, '2027-01-22T12:00:00.000Z'))
  await clock.advance(31_000)
  expect(calls.length).toBe(1)
  expect(calls[0]!.body.limits.windows.seven_day.pct).toBe(2)
})

test('a session that knows a higher value than the store sends it without a change event', { options: OPTIONS }, async ($, on) => {
  const nowS = Math.floor(T0 / 1000)
  const stored = {
    'measurement.v1': { measuredAt: nowS - 120, windows: { seven_day: { pct: 31, resetsAt: RESET_S } } },
    'sent.v1': { at: T0 - 2 * MIN, fingerprint: `seven_day:31:${Math.floor(RESET_S / 60)}:2`, measuredAt: nowS - 120 },
  }
  const { clock, calls } = await setup($, on, { store: stored })
  await measure($, week(32), ['context'])
  await clock.advance(31_000)
  expect(calls.length).toBe(1)
  expect(calls[0]!.body.limits.windows.seven_day.pct).toBe(32)
})
