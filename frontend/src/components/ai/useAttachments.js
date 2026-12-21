import { useEffect, useRef, useState } from 'react'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import { useI18n } from '../../i18n'

/* 51: files and photos for a question.
 *   POST /api/llm/attachments (multipart: file)   DELETE /{id} (before it is sent)   GET /{id}/file (the owner) */

export const ATTACHMENTS = '/api/llm/attachments'
const KIND_BY_EXT = { pdf: 'pdf', docx: 'docx', txt: 'txt', csv: 'csv', xlsx: 'xlsx', jpg: 'image', jpeg: 'image', png: 'image', webp: 'image' }

const extOf = (name) => (/\.([a-z0-9]+)$/i.exec(name || '')?.[1] || '').toLowerCase()
const kindOf = (file) => (/^image\//.test(file.type || '') ? 'image' : KIND_BY_EXT[extOf(file.name)] || 'file')
const acceptList = (accept) => String(accept || '').split(',').map((s) => s.trim().toLowerCase()).filter(Boolean)
// The server's own sentence (errorText gives a general one for "too many")
const said = (e, fallback) => (typeof e?.response?.data?.detail === 'string' && e.response.data.detail) || errorText(e, fallback)

/* The files chosen for the next question: each is uploaded at once and can be taken away until it is sent. */
export function useAttachments({ enabled, limits }) {
  const { t } = useI18n()
  const [items, setItems] = useState([])     // { key, id, name, size, kind, status, note, pct }
  const [problem, setProblem] = useState('')
  const list = useRef(items)
  list.current = items
  const uploads = useRef(new Map())          // key -> the upload's AbortController
  const gone = useRef(new Set())             // taken away while still uploading
  const seq = useRef(0)
  const maxFiles = Number(limits?.max_files) || 3
  const maxMb = Number(limits?.max_mb) || 8
  const accept = acceptList(limits?.accept)

  const patch = (key, next) => setItems((now) => now.map((f) => (f.key === key ? { ...f, ...next } : f)))
  const drop = (id) => api.delete(`${ATTACHMENTS}/${id}`).catch(() => {})     // the server clears what is left anyway

  const upload = (key, file) => {
    const ctl = new AbortController()
    uploads.current.set(key, ctl)
    const body = new FormData()
    body.append('file', file, file.name || 'file')
    let shown = 0
    api.post(ATTACHMENTS, body, {
      signal: ctl.signal,
      timeout: 300_000,       // a photo on a slow phone network
      onUploadProgress: (p) => {
        const pct = p.total ? Math.round((p.loaded / p.total) * 100) : 0
        if (pct - shown >= 10 && pct < 100) { shown = pct; patch(key, { pct }) }
      },
    }).then(({ data }) => {
      if (gone.current.has(key)) { if (data?.id) drop(data.id); return }
      patch(key, { id: data.id, name: data.name || file.name, kind: data.kind, size: data.size ?? file.size, status: data.status || 'ready', note: data.note || '', pct: null })
    }).catch((e) => {
      if (e?.code !== 'ERR_CANCELED') patch(key, { status: 'failed', note: said(e, t('ai.uploadFailed')), pct: null })
    }).finally(() => uploads.current.delete(key))
  }

  // Size, count and kind are checked here first, in plain words; the server checks again by content
  const add = (picked) => {
    const files = [...(picked || [])]
    if (!enabled || !files.length) return
    let room = maxFiles - list.current.filter((f) => f.status !== 'failed').length
    let first = ''
    const fresh = []
    for (const file of files) {
      const name = file.name || 'file'
      const ext = extOf(name)
      let why = ''
      if (room <= 0) why = t('ai.tooMany', { n: maxFiles })
      else if (!file.size) why = t('ai.emptyFile', { name })
      else if (file.size > maxMb * 1024 * 1024) why = t('ai.tooBig', { name, mb: maxMb })
      else if (accept.length && ext && !accept.includes(`.${ext}`)) {
        why = t('ai.badKind', { name, kinds: accept.map((a) => a.replace('.', '').toUpperCase()).join(', ') })
      }
      if (why) { first = first || why; continue }
      room -= 1
      seq.current += 1
      fresh.push({ key: `f${seq.current}`, file, id: null, name, size: file.size, kind: kindOf(file), status: 'uploading', note: '', pct: null })
    }
    setProblem(first)
    if (!fresh.length) return
    const chips = fresh.map(({ file: _f, ...chip }) => chip)
    list.current = [...list.current, ...chips]      // counted at once, for a second batch in the same moment
    setItems((now) => [...now, ...chips])
    for (const f of fresh) upload(f.key, f.file)
  }

  const remove = (key) => {
    const f = list.current.find((x) => x.key === key)
    if (!f) return
    gone.current.add(key)
    uploads.current.get(key)?.abort()
    if (f.id) drop(f.id)
    setItems((now) => now.filter((x) => x.key !== key))
    setProblem('')
  }

  // For a question that is being sent: what goes with it. The chips are cleared; `back` puts them back if it never left.
  const take = () => {
    const back = list.current
    const sent = back.filter((f) => f.id && f.status !== 'failed' && f.status !== 'uploading')
    for (const f of back) if (f.id && f.status === 'failed') drop(f.id)
    setItems([])
    setProblem('')
    return {
      ids: sent.map((f) => f.id),
      shown: sent.map(({ id, name, kind, size, status }) => ({ id, name, kind, size, status })),
      back: back.filter((f) => f.status !== 'failed'),
    }
  }
  const restore = (back) => { if (back?.length) setItems((now) => (now.length ? now : back)) }

  // Signing out: stop what is uploading and drop what was never sent
  useEffect(() => () => {
    for (const ctl of uploads.current.values()) ctl.abort()
    for (const f of list.current) { gone.current.add(f.key); if (f.id) drop(f.id) }
  }, [])   // eslint-disable-line react-hooks/exhaustive-deps

  const live = enabled ? items : []
  return {
    items: live,
    problem: enabled ? problem : '',
    busy: live.some((f) => f.status === 'uploading'),
    ready: live.filter((f) => f.id && f.status !== 'failed' && f.status !== 'uploading'),
    full: live.filter((f) => f.status !== 'failed').length >= maxFiles,
    limits: { max_files: maxFiles, max_mb: maxMb, accept: accept.join(',') },
    add, remove, take, restore, say: setProblem,
  }
}
