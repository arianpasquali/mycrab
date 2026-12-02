// Claude Limits (mod "mycrab"): sends the Claude plan usage windows
// to the Claude Limits app on an AWTRIX NG clock.
// Unofficial fan project, not affiliated with or endorsed by Anthropic.
//
// Data flow: session.measure -> newest measurement in $.store (shared by all
// sessions) -> PATCH http://<clock>/api/v1/apps/<app>/data with {"limits": ...}.
// Since v2 each local session also keeps its state (wait / ask / work / fail / done)
// under its own store key, and the PATCH carries {"sessions": ...} as well.
// The payload format is documented in schema/sample.json.
import type { EngineInterface, Register, SessionRateLimit } from 'claude-code'

const KINDS = ['five_hour', 'seven_day'] as const
type Kind = (typeof KINDS)[number]
type Win = { pct: number; resetsAt?: number }
type Windows = Partial<Record<Kind, Win>>
type Measurement = { measuredAt: number; windows: Windows }
type Sent = { at: number; fingerprint: string; measuredAt: number }
type Payload = { v: 1; measuredAt: number; sentAt: number; validUntil: number; windows: Windows }
// wait: a permission dialog; ask: a question or a plan to approve; fail: the turn ended with an
// error, was aborted (Esc) or refused
export type State = 'work' | 'wait' | 'ask' | 'fail' | 'done'
// `ended` marks a session that ended (a tombstone): its key stays a day, so a reader that
// misses the key for a moment cannot mistake the end for a lost write. `nr` is the session's
// number on the clock, the lowest free one when it first got a state; it never changes.
type SessionEntry = { id: string; project?: string; title?: string; state: State; since: number; seen: number; nr?: number; ended?: boolean }
type SessionItem = { id: string; project?: string; title?: string; state: State; since: number; nr?: number }
type SessionsPayload = { v: 1; seq: number; sentAt: number; validUntil: number; list: SessionItem[] }
type SentSessions = { at: number; fingerprint: string }

const MEASUREMENT_KEY = 'measurement.v1'
const SENT_KEY = 'sent.v1'
const DIAG_KEY = 'diag.v1'
const HEARTBEAT_MS = 10 * 60_000
const TICK_MS = 60_000
const DEBOUNCE_MS = 30_000
const TIMEOUT_MS = 10_000
const VALID_FOR_S = 25 * 60
// Sessions: own key per session, refreshed every minute, dropped 3 minutes after the last sign of life.
const SESSION_PREFIX = 'sess.'
const SESSIONS_SENT_KEY = 'sentSessions.v2'
const LAST_PATCH_KEY = 'lastPatch.v2'
const SEEN_TTL_MS = 3 * 60_000
const STALE_MS = 24 * 60 * 60_000
const SESSIONS_VALID_S = 12 * 60
const SESSIONS_HEARTBEAT_MS = 5 * 60_000
const STATE_DEBOUNCE_MS = 10_000
const THROTTLE_MS = 10_000
// The bridge on this computer has no script to restart, so it can hear sooner.
const LOCAL_PACE_MS = 1_000
const END_TIMEOUT_MS = 900
const MAX_SESSIONS = 5
const RANK: Record<State, number> = { wait: 0, ask: 1, work: 2, fail: 3, done: 4 }
// tools that put a question to the person instead of asking for a permission
const QUESTION_TOOLS = new Set(['AskUserQuestion', 'ExitPlanMode'])

// What Claude does right now, for the bridge only. A tool without an entry is 'other'.
export type Activity = 'think' | 'read' | 'search' | 'edit' | 'run' | 'web' | 'delegate' | 'other'
const TOOL_ACTIVITY = new Map<string, Activity>([
  ['Read', 'read'],
  ['Grep', 'search'],
  ['Glob', 'search'],
  ['Edit', 'edit'],
  ['MultiEdit', 'edit'],
  ['Write', 'edit'],
  ['NotebookEdit', 'edit'],
  ['Bash', 'run'],
  ['WebFetch', 'web'],
  ['WebSearch', 'web'],
  ['Agent', 'delegate'],
  ['Task', 'delegate'],
])

const seconds = (ms: number) => Math.floor(ms / 1000)
const round1 = (n: number) => Math.round(n * 10) / 10

// Stage of the mood, the same thresholds as the clock script (lower bound included).
export function stage(pct: number): number {
  return pct >= 95 ? 5 : pct >= 75 ? 4 : pct >= 50 ? 3 : pct >= 25 ? 2 : 1
}

const sameWindow = (a?: number, b?: number) => a !== undefined && b !== undefined && Math.abs(a - b) < 120

// The windows Claude Code reported, merged with the previous measurement: a window that
// is missing now is kept while its reset is still ahead (Claude Code drops a window for a
// moment, e.g. before the first reading); once its reset has passed it is gone.
// Within one window the usage only grows: a lower value with the same reset time comes
// from a session that last heard from the server earlier, and the higher one is kept.
export function measure(rateLimits: readonly SessionRateLimit[], nowS: number, previous?: Measurement): Windows {
  const windows: Windows = {}
  for (const kind of KINDS) {
    const limit = rateLimits.find(r => r.kind === kind)
    if (limit !== undefined) {
      const parsed = limit.resetsAt === undefined ? NaN : Date.parse(limit.resetsAt)
      const win: Win = { pct: round1(limit.percentUsed) }
      if (!Number.isNaN(parsed)) win.resetsAt = seconds(parsed)
      const old = previous?.windows[kind]
      if (old !== undefined && sameWindow(old.resetsAt, win.resetsAt) && old.pct > win.pct) win.pct = old.pct
      windows[kind] = win
      continue
    }
    const old = previous?.windows[kind]
    if (old?.resetsAt !== undefined && old.resetsAt > nowS) windows[kind] = old
  }
  return windows
}

// Only windows that are still valid go out: a window whose reset has passed is never sent.
export function validWindows(windows: Windows, nowS: number): Windows {
  const valid: Windows = {}
  for (const kind of KINDS) {
    const win = windows[kind]
    if (win !== undefined && (win.resetsAt === undefined || win.resetsAt > nowS)) valid[kind] = win
  }
  return valid
}

// What counts as a change: rounded percent, reset time to the minute, stage, set of windows.
export function fingerprint(windows: Windows): string {
  return KINDS.filter(k => windows[k] !== undefined)
    .map(k => {
      const w = windows[k] as Win
      return `${k}:${Math.round(w.pct)}:${w.resetsAt === undefined ? '-' : Math.floor(w.resetsAt / 60)}:${stage(w.pct)}`
    })
    .join('|')
}

// Six characters from a hash of the session id: the raw id never leaves the Mac.
export function shortId(sessionId: string): string {
  let h = 0x811c9dc5
  for (let i = 0; i < sessionId.length; i++) {
    h ^= sessionId.charCodeAt(i)
    h = Math.imul(h, 0x01000193) >>> 0
  }
  return h.toString(36).padStart(6, '0').slice(-6)
}

const FOLD: Record<string, string> = { Ä: 'Ae', Ö: 'Oe', Ü: 'Ue', ä: 'ae', ö: 'oe', ü: 'ue', ß: 'ss' }

// Text for the clock's font: umlauts written out, accents dropped, anything else that is not
// printable ASCII removed, spaces collapsed, cut to max characters.
export function asciiText(text: string, max: number): string | undefined {
  const out = text
    .replace(/\s+/g, ' ')
    .replace(/[ÄÖÜäöüß]/g, c => FOLD[c] ?? c)
    .normalize('NFD')
    .replace(/[^\x20-\x7e]/g, '')
    .replace(/ {2,}/g, ' ')
    .trim()
    .slice(0, max)
    .trim()
  return out === '' ? undefined : out
}

// Project name for the clock: the last part of the project folder, as it is written.
export function projectFull(root: string): string | undefined {
  return asciiText(root.replace(/[\\/]+$/, '').split(/[\\/]/).pop() ?? '', 40)
}

export const sessionTitle = (title: unknown) => (typeof title === 'string' ? asciiText(title, 60) : undefined)

export const isLocalAddress = (address: string) => /^(127\.0\.0\.1|localhost)(:\d+)?$/.test(address)

// The activity a piece of the answer starts; undefined when it starts none. Reads the
// kind and a tool's name only, never the text.
export function activityOf(chunk: { kind: string; name?: string }): Activity | undefined {
  if (chunk.kind === 'thinking') return 'think'
  if (chunk.kind === 'text') return 'other'
  return chunk.kind === 'tool' ? (TOOL_ACTIVITY.get(chunk.name ?? '') ?? 'other') : undefined
}

const alive = (e: SessionEntry, nowMs: number) => e.ended !== true && nowMs - e.seen <= SEEN_TTL_MS

// The entries the clock shows: alive ones, waiting first, then working, then done, newest first.
export function sessionList(entries: readonly SessionEntry[], nowMs: number): SessionItem[] {
  return entries
    .filter(e => alive(e, nowMs))
    .sort((a, b) => RANK[a.state] - RANK[b.state] || b.since - a.since)
    .slice(0, MAX_SESSIONS)
    .map(e => {
      const item: SessionItem = { id: e.id, state: e.state, since: e.since }
      if (e.project !== undefined) item.project = e.project
      if (e.title !== undefined) item.title = e.title
      if (e.nr !== undefined) item.nr = e.nr
      return item
    })
}

// What the clock would show differently: entries, their state, project, title and number (not the times).
export function sessionsFingerprint(list: readonly SessionItem[]): string {
  return list.map(e => JSON.stringify([e.id, e.state, e.project ?? '', e.title ?? '', e.nr ?? ''])).join('|')
}

// The lowest number no other alive session uses.
export function freeNumber(entries: readonly SessionEntry[], nowMs: number, ownId: string): number {
  const used = new Set(entries.filter(e => alive(e, nowMs) && e.id !== ownId && e.nr !== undefined).map(e => e.nr))
  let nr = 1
  while (used.has(nr)) nr += 1
  return nr
}

// A permission dialog is matched to the end of its tool call by tool name and input
// (PermissionRequest carries no tool_use_id).
function stable(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(stable).join(',')}]`
  if (value !== null && typeof value === 'object')
    return `{${Object.keys(value as Record<string, unknown>)
      .sort()
      .map(k => `${JSON.stringify(k)}:${stable((value as Record<string, unknown>)[k])}`)
      .join(',')}}`
  return JSON.stringify(value) ?? 'null'
}

export function pendingKey(tool: unknown, input: unknown): string {
  return `${String(tool)}\u0000${stable(input)}`
}

// The state of one loaded copy of the module. A hot reload creates a new one and bumps
// `generation`, so timers of the old copy stop sending.
type Ctx = {
  gen: number
  address: string
  app: string
  inFlight: boolean
  dirty: boolean
  debounced: boolean
  retries: number
  retryPending: boolean
  retried503: boolean
  lastAttempt: number
  isLocal?: boolean
  activity?: Activity
  // the session's title, as the last UserPromptSubmit or SessionStart reported it
  title?: string
  stateDebounced: boolean
  throttled: boolean
  state?: { key: string; state: State; since: number; nr: number; project?: string; title?: string }
  // permission dialogs and questions still open, by pendingKey: 'wait' or 'ask'
  pending: Map<string, 'wait' | 'ask'>
  // the session entries this copy last read, to bridge a key another process's write lost
  cache: Map<string, SessionEntry>
}

// Quiet retries after a failed send: 30 s, then 2 min, then the normal pace (next change,
// heartbeat). A 503 (clock busy) is retried once after its Retry-After.
const RETRY_MS = [30_000, 120_000]
// Status codes that a retry does not fix (wrong address, script missing, bad request).
const PERMANENT = new Set([400, 401, 403, 404, 405, 415, 422])

let generation = 0

// Last events for /clock-limits-status and for debugging; never shown in the chat by itself.
async function note($: EngineInterface, entry: Record<string, unknown>): Promise<void> {
  try {
    const old = ((await $.store.get(DIAG_KEY)) ?? {}) as Record<string, unknown>
    await $.store.set(DIAG_KEY, { ...old, ...entry, at: await $.clock.now() })
  } catch {
    // Diagnostics are optional.
  }
}

async function isLocalSession($: EngineInterface, ctx: Ctx): Promise<boolean> {
  if (ctx.isLocal === undefined) {
    try {
      ctx.isLocal = (await $.session.info()).isHosted !== true
    } catch {
      ctx.isLocal = false
    }
  }
  return ctx.isLocal
}

async function fetchWithTimeout($: EngineInterface, url: string, body: string, timeoutMs: number) {
  let timer: { cancel: () => void } | undefined
  const timeout = new Promise<undefined>(resolve => {
    timer = $.clock.after(timeoutMs, () => resolve(undefined))
  })
  try {
    return await Promise.race([
      $.http.fetch(url, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body }),
      timeout,
    ])
  } finally {
    timer?.cancel()
  }
}

// All session entries in the store, tombstones included. Entries gone for a day are removed
// (and the keys of the measurement probe of plan step V2-1). The store has no
// compare-and-swap, so a write of another process can drop a key for a moment: an entry
// this copy saw alive less than 3 minutes ago and that has no tombstone is kept from the cache.
async function readSessions($: EngineInterface, nowMs: number, ctx?: Ctx): Promise<SessionEntry[]> {
  const out: SessionEntry[] = []
  const found = new Set<string>()
  for (const key of await $.store.keys()) {
    if (key.startsWith('probe.')) {
      await $.store.delete(key)
      continue
    }
    if (!key.startsWith(SESSION_PREFIX)) continue
    const entry = (await $.store.get(key)) as SessionEntry | undefined
    if (entry === undefined || typeof entry.seen !== 'number') continue
    if (nowMs - entry.seen > STALE_MS) {
      await $.store.delete(key)
      continue
    }
    found.add(key)
    out.push(entry)
    ctx?.cache.set(key, entry)
  }
  if (ctx !== undefined) {
    for (const [key, entry] of ctx.cache) {
      if (found.has(key)) continue
      if (alive(entry, nowMs) && key !== ctx.state?.key) out.push(entry)
      else ctx.cache.delete(key)
    }
  }
  return out
}

type SendOptions = { immediate?: boolean; timeoutMs?: number }

// One PATCH with what the clock lacks: `limits` when its fingerprint changed or its
// heartbeat (10 min) is due, `sessions` when the visible list changed or its heartbeat
// (5 min) is due. At most one successful PATCH per 10 s over all sessions, because every
// PATCH restarts the script on the clock; `immediate` (session end) skips that limit.
async function send($: EngineInterface, ctx: Ctx, opts: SendOptions = {}): Promise<void> {
  if (ctx.gen !== generation || ctx.address === '') return
  if (ctx.inFlight) {
    if (opts.immediate !== true) ctx.dirty = true
    return
  }
  ctx.inFlight = true
  try {
    if (!(await isLocalSession($, ctx))) return
    const nowMs = await $.clock.now()
    const nowS = seconds(nowMs)
    if (opts.immediate !== true) {
      const last = Number((await $.store.get(LAST_PATCH_KEY)) ?? 0)
      const pause = isLocalAddress(ctx.address) ? LOCAL_PACE_MS : THROTTLE_MS
      if (nowMs - last < pause) {
        scheduleThrottled($, ctx, pause - (nowMs - last))
        return
      }
    }

    let limits: Payload | undefined
    let fp = ''
    const m = (await $.store.get(MEASUREMENT_KEY)) as Measurement | undefined
    const sent = (await $.store.get(SENT_KEY)) as Sent | undefined
    if (m !== undefined && (sent === undefined || m.measuredAt >= sent.measuredAt)) {
      const windows = validWindows(m.windows, nowS)
      if (Object.keys(windows).length > 0) {
        fp = fingerprint(windows)
        const due = sent === undefined || sent.fingerprint !== fp || nowMs - sent.at >= HEARTBEAT_MS
        if (due) limits = { v: 1, measuredAt: m.measuredAt, sentAt: nowS, validUntil: nowS + VALID_FOR_S, windows }
      }
    }

    const list = sessionList(await readSessions($, nowMs, ctx), nowMs)
    const sfp = sessionsFingerprint(list)
    const sSent = (await $.store.get(SESSIONS_SENT_KEY)) as SentSessions | undefined
    const sessionsDue =
      sSent === undefined ? list.length > 0 : sSent.fingerprint !== sfp || (list.length > 0 && nowMs - sSent.at >= SESSIONS_HEARTBEAT_MS)

    if (limits === undefined && !sessionsDue) return
    const body: { limits?: Payload; sessions?: SessionsPayload } = {}
    if (limits !== undefined) body.limits = limits
    if (sessionsDue) body.sessions = { v: 1, seq: nowMs, sentAt: nowS, validUntil: nowS + SESSIONS_VALID_S, list }

    const url = `http://${ctx.address}/api/v1/apps/${encodeURIComponent(ctx.app)}/data`
    ctx.lastAttempt = nowMs
    const response = await fetchWithTimeout($, url, JSON.stringify(body), opts.timeoutMs ?? TIMEOUT_MS)
    const status = response === undefined ? 'timeout' : response.status
    const what = { status, limits: limits === undefined ? undefined : fp, sessions: sessionsDue ? sfp : undefined, at: nowMs }
    if (response?.ok === true) {
      await $.store.set(LAST_PATCH_KEY, nowMs)
      if (limits !== undefined && m !== undefined) await $.store.set(SENT_KEY, { at: nowMs, fingerprint: fp, measuredAt: m.measuredAt })
      if (sessionsDue) await $.store.set(SESSIONS_SENT_KEY, { at: nowMs, fingerprint: sfp })
      ctx.retries = 0
      ctx.retried503 = false
      await note($, { lastSend: what })
    } else {
      await note($, { lastSend: what, lastError: { status, at: nowMs } })
      if (opts.immediate !== true) scheduleRetry($, ctx, response)
    }
  } catch (error) {
    // Silent: retried quietly, then the next change or heartbeat tries again.
    await note($, { lastError: { status: 'error', message: String(error).slice(0, 200), at: await $.clock.now() } })
    if (opts.immediate !== true) scheduleRetry($, ctx, undefined)
  } finally {
    ctx.inFlight = false
    if (ctx.dirty) {
      ctx.dirty = false
      void send($, ctx)
    }
  }
}

// A retry finds out by itself what the clock still lacks (nothing is stored as sent).
function scheduleRetry($: EngineInterface, ctx: Ctx, response: { status: number; headers: Record<string, string> } | undefined): void {
  if (ctx.retryPending) return
  if (response !== undefined && PERMANENT.has(response.status)) return
  let wait: number | undefined
  if (response?.status === 503 && !ctx.retried503) {
    ctx.retried503 = true
    const after = Number(response.headers['retry-after'] ?? response.headers['Retry-After'] ?? 2)
    wait = (Number.isFinite(after) && after > 0 ? after : 2) * 1000
  } else if (ctx.retries < RETRY_MS.length) {
    wait = RETRY_MS[ctx.retries]
    ctx.retries += 1
  }
  if (wait === undefined) {
    ctx.retries = 0
    ctx.retried503 = false
    return
  }
  ctx.retryPending = true
  $.clock.after(wait, () => {
    ctx.retryPending = false
    void send($, ctx)
  })
}

function scheduleThrottled($: EngineInterface, ctx: Ctx, waitMs: number): void {
  if (ctx.throttled) return
  ctx.throttled = true
  $.clock.after(waitMs, () => {
    ctx.throttled = false
    void send($, ctx)
  })
}

function scheduleSend($: EngineInterface, ctx: Ctx): void {
  if (ctx.debounced) return
  ctx.debounced = true
  $.clock.after(DEBOUNCE_MS, () => {
    ctx.debounced = false
    void send($, ctx)
  })
}

function scheduleStateSend($: EngineInterface, ctx: Ctx): void {
  if (ctx.stateDebounced) return
  ctx.stateDebounced = true
  $.clock.after(isLocalAddress(ctx.address) ? LOCAL_PACE_MS : STATE_DEBOUNCE_MS, () => {
    ctx.stateDebounced = false
    void send($, ctx)
  })
}

const tombstone = (entry: { id: string; since: number }, nowMs: number): SessionEntry => ({
  id: entry.id,
  state: 'done',
  since: entry.since,
  seen: nowMs,
  ended: true,
})

// This session's state under its own key (no other session writes it). The session id is
// read anew each time, because /clear starts a new one.
async function setState($: EngineInterface, ctx: Ctx, state: State): Promise<void> {
  try {
    if (!(await isLocalSession($, ctx))) return
    const sessionId = await $.session.id()
    const key = SESSION_PREFIX + sessionId
    if (ctx.state?.key === key && ctx.state.state === state) return
    const nowMs = await $.clock.now()
    const id = shortId(sessionId)
    if (ctx.state !== undefined && ctx.state.key !== key) {
      await $.store.set(ctx.state.key, tombstone({ id: shortId(ctx.state.key.slice(SESSION_PREFIX.length)), since: ctx.state.since }, nowMs))
      ctx.state = undefined
    }
    // after a reload the module has no state yet, but the session keeps the number it had
    const existing = ctx.state === undefined ? ((await $.store.get(key)) as SessionEntry | undefined) : undefined
    const kept = existing !== undefined && existing.ended !== true ? existing.nr : undefined
    const nr = ctx.state?.nr ?? kept ?? freeNumber(await readSessions($, nowMs, ctx), nowMs, id)
    const entry: SessionEntry = { id, state, since: seconds(nowMs), seen: nowMs, nr }
    const project = projectFull(await $.session.root())
    if (project !== undefined) entry.project = project
    if (ctx.title !== undefined) entry.title = ctx.title
    await $.store.set(key, entry)
    ctx.state = { key, state, since: entry.since, nr, project: entry.project, title: entry.title }
    scheduleStateSend($, ctx)
  } catch {
    // The next event tries again.
  }
}

// Every minute: this session is still alive. A key that another process's write dropped
// is written again.
async function refreshSeen($: EngineInterface, ctx: Ctx): Promise<void> {
  if (ctx.state === undefined) return
  const sessionId = await $.session.id()
  const key = SESSION_PREFIX + sessionId
  const nowMs = await $.clock.now()
  if (key !== ctx.state.key) {
    // /clear: the old entry ends, the new session gets one with its first turn.
    await $.store.set(ctx.state.key, tombstone({ id: shortId(ctx.state.key.slice(SESSION_PREFIX.length)), since: ctx.state.since }, nowMs))
    ctx.state = undefined
    ctx.pending.clear()
    scheduleStateSend($, ctx)
    return
  }
  const entry = (await $.store.get(key)) as SessionEntry | undefined
  const fresh: SessionEntry = entry ?? { id: shortId(sessionId), state: ctx.state.state, since: ctx.state.since, seen: nowMs, nr: ctx.state.nr }
  if (entry === undefined && ctx.state.project !== undefined) fresh.project = ctx.state.project
  if (entry === undefined && ctx.state.title !== undefined) fresh.title = ctx.state.title
  await $.store.set(key, { ...fresh, seen: nowMs })
}

async function heartbeat($: EngineInterface, ctx: Ctx): Promise<void> {
  try {
    await refreshSeen($, ctx)
    if (ctx.retryPending || ctx.address === '') return
    const now = await $.clock.now()
    // limits: 10 minutes after the last successful send of any session, and never sooner
    // than 10 minutes after this session's own last attempt (retries have their own pace).
    const sent = (await $.store.get(SENT_KEY)) as Sent | undefined
    const limitsDue = now - Math.max(sent?.at ?? 0, ctx.lastAttempt) >= HEARTBEAT_MS
    // sessions: every 5 minutes while the list is not empty, and when it changed (an entry expired).
    const list = sessionList(await readSessions($, now, ctx), now)
    const sSent = (await $.store.get(SESSIONS_SENT_KEY)) as SentSessions | undefined
    const sessionsDue =
      sSent !== undefined && (sSent.fingerprint !== sessionsFingerprint(list) || (list.length > 0 && now - sSent.at >= SESSIONS_HEARTBEAT_MS))
    if (limitsDue || sessionsDue) await send($, ctx)
  } catch {
    // Next tick tries again.
  }
}

// Session end: the own entry ends at once, and one quick attempt tells the clock.
async function endSession($: EngineInterface, ctx: Ctx): Promise<void> {
  try {
    if (ctx.state === undefined) return
    await $.store.set(ctx.state.key, tombstone({ id: shortId(ctx.state.key.slice(SESSION_PREFIX.length)), since: ctx.state.since }, await $.clock.now()))
    ctx.cache.delete(ctx.state.key)
    ctx.state = undefined
    ctx.pending.clear()
    if (!ctx.inFlight) await send($, ctx, { immediate: true, timeoutMs: END_TIMEOUT_MS })
  } catch {
    // The entry would expire after 3 minutes anyway.
  }
}

// While dialogs are open the session waits: for a permission if one is open, else for an answer.
const waiting = (ctx: Ctx): State | undefined =>
  ctx.pending.size === 0 ? undefined : [...ctx.pending.values()].includes('wait') ? 'wait' : 'ask'
const isWaiting = (ctx: Ctx) => ctx.state?.state === 'wait' || ctx.state?.state === 'ask'

async function opened($: EngineInterface, ctx: Ctx, tool: unknown, input: unknown): Promise<void> {
  ctx.pending.set(pendingKey(tool, input), QUESTION_TOOLS.has(String(tool)) ? 'ask' : 'wait')
  await setState($, ctx, waiting(ctx) as State)
}

// The session's title changed: the entry gets it, the clock with the next send.
async function retitle($: EngineInterface, ctx: Ctx, raw: unknown): Promise<void> {
  try {
    const title = sessionTitle(raw)
    if (title === undefined || title === ctx.title) return
    ctx.title = title
    if (ctx.state === undefined) return
    const entry = (await $.store.get(ctx.state.key)) as SessionEntry | undefined
    if (entry === undefined || entry.ended === true) return
    await $.store.set(ctx.state.key, { ...entry, title, seen: await $.clock.now() })
    ctx.state = { ...ctx.state, title }
    scheduleStateSend($, ctx)
  } catch {
    // The next prompt brings the title again.
  }
}

// A dialog was answered (the tool ran, failed or was denied): "waits" ends once no other
// dialog of this session is open.
async function answered($: EngineInterface, ctx: Ctx, tool: unknown, input: unknown): Promise<void> {
  const key = pendingKey(tool, input)
  if (ctx.pending.has(key)) ctx.pending.delete(key)
  else {
    // the input may come back normalized: take the oldest open dialog of the same tool
    const prefix = `${String(tool)}\u0000`
    const same = [...ctx.pending.keys()].find(k => k.startsWith(prefix))
    if (same === undefined) return
    ctx.pending.delete(same)
  }
  if (!isWaiting(ctx)) return
  await setState($, ctx, waiting(ctx) ?? 'work')
}

// The main loop sends its next request: every tool result is back, no dialog is open.
async function movedOn($: EngineInterface, ctx: Ctx): Promise<void> {
  ctx.pending.clear()
  if (isWaiting(ctx)) await setState($, ctx, 'work')
}

// Tells the bridge at once, next to the stream and not in it: the answer never waits for this.
function setActivity($: EngineInterface, ctx: Ctx, activity: Activity | undefined): void {
  if (activity === undefined || activity === ctx.activity || !isLocalAddress(ctx.address)) return
  ctx.activity = activity
  $.clock.after(0, () => void sendActivity($, ctx, activity))
}

async function sendActivity($: EngineInterface, ctx: Ctx, kind: Activity): Promise<void> {
  try {
    if (ctx.gen !== generation || !(await isLocalSession($, ctx))) return
    const url = `http://${ctx.address}/api/v1/apps/${encodeURIComponent(ctx.app)}/data`
    const activity = { id: shortId(await $.session.id()), kind, at: await $.clock.now() }
    await fetchWithTimeout($, url, JSON.stringify({ activity }), END_TIMEOUT_MS)
  } catch {
    // Without it the clock shows the hammer.
  }
}

async function recordMeasurement($: EngineInterface, ctx: Ctx, rateLimits: readonly SessionRateLimit[]): Promise<void> {
  try {
    const nowS = seconds(await $.clock.now())
    const previous = (await $.store.get(MEASUREMENT_KEY)) as Measurement | undefined
    const windows = measure(rateLimits, nowS, previous)
    await $.store.set(MEASUREMENT_KEY, { measuredAt: nowS, windows })
    scheduleSend($, ctx)
  } catch {
    // Measuring again with the next turn.
  }
}

// True while no measurement is stored, or when this session's reading would change the
// stored one (another session stored an older, lower value, for example).
async function differsFromStore($: EngineInterface, rateLimits: readonly SessionRateLimit[]): Promise<boolean> {
  try {
    const stored = (await $.store.get(MEASUREMENT_KEY)) as Measurement | undefined
    if (stored === undefined) return true
    const nowS = seconds(await $.clock.now())
    return fingerprint(measure(rateLimits, nowS, stored)) !== fingerprint(stored.windows)
  } catch {
    return false
  }
}

// At session start (and after a hot reload) the session may already know the windows.
async function takeCurrentUsage($: EngineInterface, ctx: Ctx): Promise<void> {
  try {
    const usage = await $.session.usage({ breakdown: 'summary' })
    await note($, { start: { address: ctx.address !== '', app: ctx.app, windows: usage.rateLimits.length } })
    if (usage.rateLimits.length > 0) await recordMeasurement($, ctx, usage.rateLimits)
  } catch {
    // The next session.measure measures.
  }
}

function startHeartbeat($: EngineInterface, ctx: Ctx): void {
  try {
    $.clock.every(TICK_MS, () => void heartbeat($, ctx))
  } catch {
    // Without the timer only changes are sent.
  }
}

const STATUS_COMMAND = 'clock-limits-status'

async function registerStatusCommand($: EngineInterface): Promise<void> {
  try {
    await $.command.register({
      name: STATUS_COMMAND,
      description: 'Claude Limits: what the mod last sent to the AWTRIX clock and the windows Claude Code reports',
      immediate: true,
    })
  } catch {
    // Sending works without the command.
  }
}

const iso = (ms: unknown) => (typeof ms === 'number' ? new Date(ms).toISOString() : 'never')

async function statusText($: EngineInterface, ctx: Ctx): Promise<string> {
  const lines: string[] = []
  lines.push(`Clock: ${ctx.address === '' ? 'no address set, nothing is sent' : ctx.address}, app ${ctx.app}`)
  lines.push(`This session: ${ctx.state?.state ?? 'no state yet'}; project ${ctx.state?.project ?? '?'}; title ${ctx.title ?? 'not known yet'}`)
  try {
    const sent = (await $.store.get(SENT_KEY)) as Sent | undefined
    const diag = ((await $.store.get(DIAG_KEY)) ?? {}) as Record<string, any>
    const m = (await $.store.get(MEASUREMENT_KEY)) as Measurement | undefined
    lines.push(`Last successful send: ${iso(sent?.at)}${sent === undefined ? '' : ` (${sent.fingerprint})`}`)
    const err = diag.lastError
    lines.push(`Last error: ${err === undefined ? 'none' : `${err.status} at ${iso(err.at)}${err.message ? `, ${err.message}` : ''}`}`)
    lines.push(`Stored measurement: ${m === undefined ? 'none' : `${JSON.stringify(m.windows)}, measured ${iso(m.measuredAt * 1000)}`}`)
    const now = await $.clock.now()
    lines.push(`Sessions the clock gets: ${JSON.stringify(sessionList(await readSessions($, now, ctx), now))}`)
  } catch {
    lines.push('Store not readable.')
  }
  try {
    const usage = await $.session.usage({ breakdown: 'summary' })
    lines.push(`Reported now by Claude Code (rateLimits): ${usage.rateLimits.length === 0 ? 'none yet' : JSON.stringify(usage.rateLimits)}`)
  } catch {
    lines.push('Reported now by Claude Code: not readable.')
  }
  return lines.join('\n')
}

export const register: Register = (on, options) => {
  const ctx: Ctx = {
    gen: ++generation,
    address: String(options.clock_address ?? '').trim(),
    app: String(options.app_name ?? 'ClaudeLimits').trim() || 'ClaudeLimits',
    inFlight: false,
    dirty: false,
    debounced: false,
    retries: 0,
    retryPending: false,
    retried503: false,
    lastAttempt: 0,
    stateDebounced: false,
    throttled: false,
    pending: new Map(),
    cache: new Map(),
  }
  const main = (e: unknown) => (e as { agentId?: string }).agentId === undefined

  on('session.start', async ($, e, next) => {
    const started = await next(e)
    startHeartbeat($, ctx)
    await registerStatusCommand($)
    await takeCurrentUsage($, ctx)
    return started
  })

  // A new measurement when a window moved, and also while none is stored yet: a window
  // that does not move never shows up in `changed` after the first reading. Every reading
  // also checks whether the clock still lacks the current state (e.g. after a failed send).
  on('session.measure', async ($, e, next) => {
    const result = await next(e)
    if (e.rateLimits.length > 0 && (e.changed.includes('rateLimits') || (await differsFromStore($, e.rateLimits))))
      await recordMeasurement($, ctx, e.rateLimits)
    else if (e.rateLimits.length > 0) scheduleSend($, ctx)
    return result
  })

  on('command.run', { command: STATUS_COMMAND }, async $ => ({ text: await statusText($, ctx) })).catch(() => ({
    text: 'Claude Limits: status not readable.',
  }))

  // Session states, measured in plan steps V2-1 and V3-1 (logs/2026-11-28_v2-1_ereignis-messung.jsonl,
  // logs/2026-11-29_v3-1_messung-titel-plan-esc.jsonl): works from the main loop's turn start until
  // its end; waits while a permission dialog is open, asks while a question or a plan waits
  // (PermissionRequest with AskUserQuestion or ExitPlanMode), also for a subagent's dialog; each
  // dialog ends when its tool ran, failed or was denied, and all of them when the main loop sends
  // its next request; done when the main loop's turn ends with an answer, fail when it ends
  // aborted (Esc), refused or with an error.
  // No hook on tool.call or tool.run: such a hook turns off running tools in the background.
  // So an approved tool still shows "waits" until it has run.
  on('turn.start', async ($, e, next) => {
    if (main(e)) {
      await setState($, ctx, 'work')
      setActivity($, ctx, 'other')
    }
    return next(e)
  })
  on('turn.step', async function* ($, e, next) {
    if (main(e) && (ctx.pending.size > 0 || isWaiting(ctx))) await movedOn($, ctx)
    const stream = next(e)
    for await (const chunk of stream) {
      if (main(e)) setActivity($, ctx, activityOf(chunk))
      yield chunk
    }
    return await stream.result
  })
  // These hooks only watch: whatever fails, the verdict beneath stands unchanged.
  on('classic.PermissionRequest', async ($, e, next) => (await opened($, ctx, e.tool_name, e.tool_input), next(e))).catch(($, e, next) =>
    next(e),
  )
  on('classic.PermissionDenied', async ($, e, next) => (await answered($, ctx, e.tool_name, e.tool_input), next(e))).catch(($, e, next) =>
    next(e),
  )
  on('classic.PostToolUse', async ($, e, next) => (await answered($, ctx, e.tool_name, e.tool_input), next(e))).catch(($, e, next) => next(e))
  on('classic.PostToolUseFailure', async ($, e, next) => (await answered($, ctx, e.tool_name, e.tool_input), next(e))).catch(($, e, next) =>
    next(e),
  )
  on('turn.complete', async ($, e, next) => {
    const result = await next(e)
    if (main(e)) {
      ctx.pending.clear()
      await setState($, ctx, e.reason === 'answer' ? 'done' : 'fail')
    }
    return result
  })
  on('classic.StopFailure', async ($, e, next) => ((e as { agent_id?: string }).agent_id === undefined && (await setState($, ctx, 'fail')), next(e))).catch(
    ($, e, next) => next(e),
  )
  // The title (measured in plan step V3-1, logs/2026-11-29_v3-1_messung-titel-plan-esc.jsonl):
  // missing at the first prompt of a new session, then carried by every UserPromptSubmit.
  on('classic.SessionStart', async ($, e, next) => (await retitle($, ctx, e.session_title), next(e))).catch(($, e, next) => next(e))
  on('classic.UserPromptSubmit', async ($, e, next) => (await retitle($, ctx, e.session_title), next(e))).catch(($, e, next) => next(e))
  on('session.end', async ($, e, next) => (await endSession($, ctx), next(e)))
}
