import { API_BASE } from '../../services/config'
import { refreshAccessToken } from '../../services/api'
import { errorText } from '../../services/errors'

/* The chat's plain parts: the stream of one answer, a saved chat's rows, and the steps of an answer with their times. */

export const MAX_QUESTION = 4000
export const NO_FILES = { ids: [], shown: [], back: [] }
// The server's name for the step that reads an attached file (its label is the file's name)
export const FILE_TOOL = 'get_attached_file'

/** POST the question and return the streaming response.
 *  The chat must use fetch (axios cannot stream), so it misses the axios
 *  interceptor that refreshes an expired access token — do it here instead,
 *  otherwise every chat after 30 minutes fails with a bare 401. */
export async function openStream(body, signal, path = '/api/llm/query/stream') {
  const send = (token) =>
    fetch(`${API_BASE}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify(body),
      signal,
    })

  let res = await send(localStorage.getItem('token'))
  if (res.status === 401) {
    res = await send(await refreshAccessToken())
  }
  if (!res.ok) {
    let detail = `Request failed (HTTP ${res.status})`
    try {
      const said = (await res.json()).detail
      if (typeof said === 'string' && said) detail = said
      else if (Array.isArray(said) && typeof said[0]?.msg === 'string') detail = said[0].msg
    } catch { /* not JSON */ }
    const error = new Error(detail)
    error.status = res.status
    throw error
  }
  return res
}

// Why an answer failed: the server's own sentence, or the app's when nothing answered (never "Failed to fetch")
export const failText = (e) => (e?.status ? e.message : errorText(e instanceof TypeError ? { message: 'Network Error' } : e))

// A saved chat's rows (GET /api/llm/conversations/{id}) as the chat shows them
export function fromServer(rows) {
  return (rows || []).map((m) => {
    if (m.role === 'user') return { role: 'user', text: m.content || '', files: m.files || [] }
    if (m.role === 'confirm') return m.action ? { role: 'confirm', action: m.action, state: m.state || 'expired' } : null
    if (m.role === 'document') return m.doc ? { role: 'document', doc: m.doc } : null
    if (m.role !== 'assistant') return null
    const steps = m.steps || []
    const totalMs = m.total_ms ?? (steps.length ? steps.reduce((n, s) => n + (s.ms || 0), 0) : null)
    return { role: 'ai', text: m.content || '', steps, totalMs, trace: m.trace_id || null, links: m.links || [], stopped: !!m.stopped }
  }).filter(Boolean)
}

/* The steps of one answer, timed on the client from when each stream event arrives. */
export const READ_TOOL = /^(get|list|search|preview|verify)_/
// The server's label (already in the person's language), else one made from the tool name
export const toolLabel = (s) => s?.label || (s?.name || '').replace(/^(get|list|search|preview)_/, '').replace(/_/g, ' ')
// Older streams name the tool only in the status text
export const toolFromText = (text) => /^(?:Looking up|Doing it):\s*(.+?)…?$/.exec(text || '')?.[1].trim().replace(/ /g, '_')

export function startTurn() {
  const t0 = performance.now()
  return { t0, steps: [], open: { kind: 'think', start: t0, at: Date.now() }, totalMs: null }
}

export function openStep(turn, kind, extra) {
  turn.open = { kind, start: performance.now(), at: Date.now(), ...extra }
}

export function closeStep(turn, extra) {
  const s = turn.open
  turn.open = null
  if (!s) return
  const now = performance.now()
  const step = { ...s, ms: now - s.start, ...extra }
  if (s.kind === 'think') {
    if (step.ms < 150) return
    const prev = turn.steps[turn.steps.length - 1]
    if (prev?.kind === 'think') { prev.ms = now - prev.start; return }
  }
  turn.steps.push(step)
}

export function finishTurn(turn) {
  if (turn.totalMs != null) return
  closeStep(turn)
  turn.totalMs = performance.now() - turn.t0
}

export const snapTurn = (turn) => ({ steps: turn.steps.map((s) => ({ ...s })), t0: turn.t0, live: turn.open && { ...turn.open }, totalMs: turn.totalMs })

export const secs = (ms) => (ms < 1000 ? `${(ms / 1000).toFixed(1)}s` : `${Math.round(ms / 1000)}s`)
