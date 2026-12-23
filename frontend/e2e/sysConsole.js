// 57: the System Console's API scripted for the Settings tab (central_settings_57, face_models). Every call is kept in
// s.calls; s.reply['PUT /settings/email'] = { status, ... } (or a function of the body) answers one call another way.

export const problem = (status, code, detail, errors) => ({
  status, contentType: 'application/problem+json',
  body: JSON.stringify({ type: `/errors/${code}`, title: 'Error', status, code, detail, ...(errors ? { errors } : {}) }),
})

export const aiView = (o = {}) => ({
  url: 'http://ollama.local:11434', env_url: 'http://ollama:11434', api_key_set: true, api_key_hint: '…cdef', pinned_model: '', env_model: '',
  active: { model: 'qwen3:32b', auto: true, thinking: false, source: 'auto' }, warning: null, error: null,
  models: [
    { name: 'qwen3:32b', params_b: 32, parameter_size: '32.8B', capabilities: ['completion', 'tools'], usable: true, context_length: 40960 },
    { name: 'llama3.1:8b', params_b: 8, parameter_size: '8.0B', capabilities: ['completion', 'tools'], usable: true },
    { name: 'nomic-embed-text:latest', params_b: 0.1, parameter_size: '137M', capabilities: ['embedding'], usable: false },
  ],
  ocr: { pinned_model: '', active: 'qwen2.5vl:7b', warning: null, error: null, models: [{ name: 'qwen2.5vl:7b', parameter_size: '8.3B' }] },
  features: { everyone: true, history: true, files: true, voice: true }, chat_days: 90, ...o,
})

export const faceModel = (id, name, o = {}) => ({
  id, name, url: `http://face-${id}.example.com:8000`, has_api_key: true, api_key_hint: `…${id}abc`, location_ids: [], is_active: true, online: true,
  last_check_at: '2026-12-22T09:00:00', last_error: null, info: null, is_default: id === 1, default: id === 1, camera_url: '', live_camera_id: null,
  aie_project_id: '', ...o,
})

export const msgView = (o = {}) => ({
  provider: 'meta', sms_via: 'provider', channel: 'whatsapp', events: { payslip_ready: true, leave_decided: true },
  templates: { payslip_ready: 'hrms_payslip_ready', leave_decided: 'hrms_leave_decided' },
  meta: { phone_number_id: '1234567890', api_version: 'v20.0' }, twilio: { account_sid: '', from_sms: '', from_whatsapp: '', content_sids: {} },
  android: { url: '', username: '', limit_minute: 20, limit_day: 300 },
  india: { mode: 'msg91', pe_id: '', header: '', templates: {}, report_secret: 'r', generic: {} },
  event_labels: { payslip_ready: 'Payslip ready', leave_decided: 'Leave decided' }, event_params: { payslip_ready: ['name', 'month'], leave_decided: ['name', 'status'] },
  has_meta_token: true, has_twilio_token: false, has_android_password: false, has_india_key: false, dlt_rows: [], report_url: null,
  channels_ready: { whatsapp: 'meta', sms: null }, ...o,
})

export const emailView = (o = {}) => ({
  source: 'app', host: 'smtp.example.com', port: 587, user: 'hr@example.com', from_name: 'HR Manager', security: 'starttls', password_set: true, ready: true,
  env: { host: 'smtp.env.example.com', port: 587, user: 'env@example.com', from_name: 'HR', password_set: true }, ...o,
})

export const backupView = (o = {}) => ({
  status: 'ok', warnings: ['restore_check_due'],
  last_run: { at: '2026-12-22T01:00:00Z', ok: true, set: '20261222-0100', step: 'done', seconds: 42, encrypted: true, copied: true },
  last_success: { at: '2026-12-22T01:00:00Z', set: '20261222-0100', db_bytes: 52428800, docs_bytes: 104857600, documents: 1200, encrypted: true, keep_days: 30, copied: true },
  restore_check: null, ...o,
})

const SITES = [
  { id: 11, name: 'Pune Plant', company_id: 1, company: 'Dataviv', is_active: true, timezone: 'Asia/Kolkata' },
  { id: 12, name: 'Bengaluru Office', company_id: 1, company: 'Dataviv', is_active: true, timezone: 'Asia/Kolkata' },
  { id: 21, name: 'Dubai Yard', company_id: 2, company: 'Shreeji UAE', is_active: true, timezone: 'Asia/Dubai' },
]

const issue = (code, level, text) => ({ code, level, text, who: 'root', tab: 'settings', company_id: null, company: null })
export const overviewWithIssues = () => ({
  time: '2026-12-22T10:00:00Z', status: 'attention', health: null,
  counts: { companies: 0, good: 0, attention: 0, not_set_up: 0, off: 0, issues_high: 1, issues_medium: 0, issues_low: 1 },
  companies: [],
  issues: [issue('backup_failed', 'high', 'The last backup failed.'), issue('alerts_off', 'low', 'Alerts go to HR in the app only: add an IT alert email to tell IT too.')],
})

// The console signed in with a token: a real root's (rootToken()) or the scripted one
export const consoleToken = (page, token = 'e2e.mock.token') => page.addInitScript((t) => {
  sessionStorage.setItem('sys_token', t)
  sessionStorage.setItem('sys_token_exp', String(Date.now() + 14 * 60_000))
}, token)

export async function mockConsole(page, over = {}) {
  const s = {
    calls: [], reply: {}, sites: SITES, overview: overviewWithIssues(),
    ai: aiView(), messaging: msgView(), email: emailView(), backup: backupView(),
    face: [faceModel(1, 'Central Model', { location_ids: [11] }),
      faceModel(2, 'Dubai Model', { is_default: false, default: false, online: false, last_error: 'Connection refused', has_api_key: false, api_key_hint: '' })],
    alerts: { it_email: '', source: 'env', env_it_email: '', email_ready: true },
    scanner: { host: 'clamav', port: 3310, source: 'env', env: { host: 'clamav', port: 3310 }, status: { enabled: true, state: 'up', version: 'ClamAV 1.4.1/27500' } },
    walink: { meta_webhook: 'https://hrms.example/api/messaging/whatsapp/webhook', twilio_webhook: 'https://hrms.example/api/messaging/whatsapp/twilio',
      verify_token: 'tok-1', has_app_secret: false, enabled: false, provider: 'test' },
    ...over,
  }
  s.last = (method, path) => [...s.calls].reverse().find((c) => c.method === method && c.path === path)
  await consoleToken(page)
  await page.route('**/api/system/**', async (route) => {
    const req = route.request()
    const method = req.method()
    const path = new URL(req.url()).pathname.replace(/^.*\/api\/system/, '')
    let body = null
    try { body = req.postDataJSON() } catch { body = null }
    s.calls.push({ method, path, body })
    const json = (j, status = 200) => route.fulfill({ status, json: j })
    const scripted = s.reply[`${method} ${path}`]
    if (scripted) return route.fulfill(typeof scripted === 'function' ? scripted(body) : scripted)
    const face = path.match(/^\/settings\/face-servers\/(\d+)(\/secret|\/check)?$/)
    const model = face && s.face.find((m) => m.id === Number(face[1]))

    if (method === 'GET') {
      if (path === '/me') return json({ name: 'E2E Root', email: 'root@example.com', app: false, email_ready: true, public_url_set: true })
      if (path === '/overview') return json(s.overview)
      if (path === '/factories') return json(s.sites)
      if (['/companies', '/admins', '/roots', '/audit'].includes(path)) return json([])
      if (path === '/profile-catalog') return json({ presets: [], questions: [], modules: [], states: [], languages: [] })
      if (path === '/company-kinds') return json({ kinds: [], modules: [], presets: {}, pay_mode: {} })
      if (path === '/settings/face-servers') return json(s.face)
      if (path === '/settings/messaging/dlt-templates.xlsx') return route.fulfill({ status: 200, contentType: 'application/octet-stream', body: 'xlsx' })
      const key = path.replace('/settings/', '')
      if (['ai', 'messaging', 'email', 'alerts', 'scanner', 'backup'].includes(key)) return json(s[key])
      if (key === 'whatsapp-link') return json(s.walink)
    }
    if (method === 'PUT' && path === '/settings/ai') {
      const b = body || {}
      if ('model' in b) Object.assign(s.ai, { pinned_model: b.model, active: { ...s.ai.active, model: b.model || 'qwen3:32b', auto: !b.model } })
      if ('ocr_model' in b) s.ai.ocr = { ...s.ai.ocr, pinned_model: b.ocr_model, active: b.ocr_model || 'qwen2.5vl:7b' }
      if ('url' in b) Object.assign(s.ai, { url: b.url || s.ai.env_url, ...('api_key' in b ? {} : { api_key_set: false, api_key_hint: '' }) })
      if ('api_key' in b) Object.assign(s.ai, { api_key_set: !!b.api_key, api_key_hint: b.api_key ? `…${b.api_key.slice(-4)}` : '' })
      return json(s.ai)
    }
    if (method === 'POST' && path === '/settings/ai/test') return json({ ok: true, model: s.ai.active.model, auto: true, reply: 'OK', seconds: 1.2 })
    if (method === 'POST' && path === '/settings/face-servers') {
      const id = Math.max(0, ...s.face.map((m) => m.id)) + 1
      const m = faceModel(id, body.name, { url: body.url, has_api_key: !!body.api_key, api_key_hint: body.api_key ? `…${body.api_key.slice(-4)}` : '',
        location_ids: body.location_ids || [], is_default: !!body.is_default, aie_project_id: body.aie_project_id || '' })
      if (m.is_default) s.face.forEach((x) => { x.is_default = false })
      s.face.push(m)
      return json({ ...m, webhook_secret: 'whsec-added-once-5f3a9c' }, 201)
    }
    if (model && method === 'PUT') {
      const b = { ...body }
      if ('api_key' in b) Object.assign(model, { has_api_key: !!b.api_key, api_key_hint: b.api_key ? `…${b.api_key.slice(-4)}` : '' })
      delete b.api_key
      if (b.is_default) s.face.forEach((x) => { x.is_default = x.id === model.id })
      Object.assign(model, b)
      return json(model)
    }
    if (model && method === 'POST' && face[2] === '/secret') return json({ ...model, webhook_secret: 'whsec-rotated-once-8e21d4' })
    if (model && method === 'POST' && face[2] === '/check') { Object.assign(model, { online: true, last_error: null }); return json(model) }
    if (model && method === 'DELETE') { s.face = s.face.filter((m) => m !== model); return route.fulfill({ status: 204, body: '' }) }
    if (method === 'PUT' && path === '/settings/messaging') {
      const b = { ...body }
      for (const [k, flag] of [['meta_token', 'has_meta_token'], ['twilio_token', 'has_twilio_token'], ['android_password', 'has_android_password'], ['india_key', 'has_india_key']]) {
        if (b[k]) s.messaging[flag] = true
        delete b[k]
      }
      Object.assign(s.messaging, b)
      return json(s.messaging)
    }
    if (method === 'PUT' && path === '/settings/whatsapp-link') {
      if (body.new_verify_token) s.walink.verify_token = 'tok-2'
      if (body.app_secret) s.walink.has_app_secret = true
      return json(s.walink)
    }
    if (method === 'POST' && path === '/settings/messaging/test') return json({ ok: true, status: 'test', channel: body.channel || 'whatsapp', provider: 'test', error: null })
    if (method === 'PUT' && path === '/settings/email') {
      const { password, ...rest } = body
      Object.assign(s.email, rest, { source: 'app', ...(password ? { password_set: true } : {}) })
      return json(s.email)
    }
    if (method === 'DELETE' && path === '/settings/email') { Object.assign(s.email, s.email.env, { source: 'env', security: 'starttls' }); return json(s.email) }
    if (method === 'POST' && path === '/settings/email/test') return json({ ok: true, error: null })
    if (method === 'PUT' && path === '/settings/alerts') {
      Object.assign(s.alerts, body.use_env ? { source: 'env', it_email: s.alerts.env_it_email } : { source: 'app', it_email: body.it_email || '' })
      return json(s.alerts)
    }
    if (method === 'PUT' && path === '/settings/scanner') {
      if (body.use_env) Object.assign(s.scanner, { ...s.scanner.env, source: 'env', status: { enabled: true, state: 'up', version: 'ClamAV 1.4.1/27500' } })
      else Object.assign(s.scanner, { host: body.host, port: body.port, source: 'app', status: body.host ? { enabled: true, state: 'up', version: 'ClamAV 1.4.1/27500' } : { enabled: false, state: 'off' } })
      return json(s.scanner)
    }
    return route.fulfill({ status: 404, json: { detail: `not scripted: ${method} ${path}` } })
  })
  return s
}
