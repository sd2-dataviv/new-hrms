// 57 (E): Central Settings. The root sets the servers and keys once, on System Console → Settings (7 cards that load and
// save on their own; keys never shown; the server's words on the card or its field). HR keeps its own choices and sees
// the rest read-only. The console's API is scripted (e2e/sysConsole.js); the HR part runs on the stack as admin.
import AxeBuilder from '@axe-core/playwright'
import { test, expect, apiAs } from './fixtures.js'
import { mockConsole, problem } from './sysConsole.js'

const NOTE = 'Set by your system admin (System Console → Settings)'
const CARDS = ['ai', 'face', 'messaging', 'email', 'alerts', 'scanner', 'backup']
const lastBody = (s, method, path) => () => s.last(method, path)?.body

test('the Settings tab: seven cards with their state, keys never shown, the backups read-only, no axe errors', async ({ page }) => {
  const s = await mockConsole(page)
  await page.goto('/system?tab=settings')
  await expect(page.getByTestId('sys-tab-settings')).toHaveAttribute('aria-current', 'page')
  await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible()
  for (const id of CARDS) {
    await expect(page.getByTestId(`set-${id}`)).toBeVisible()
    await expect(page.getByTestId(`set-${id}-status`)).toBeVisible()
  }
  await expect(page.getByTestId('set-skeleton')).toHaveCount(0)

  // a key is a password field, empty, with only its state beside it
  for (const [id, state] of [['set-ai-key', 'Saved (…cdef)'], ['msg-mtoken', 'Saved'], ['set-email-password', 'Saved']]) {
    await expect(page.getByTestId(id)).toHaveAttribute('type', 'password')
    await expect(page.getByTestId(id)).toHaveAttribute('autocomplete', 'new-password')
    await expect(page.getByTestId(id)).toHaveValue('')
    await expect(page.getByTestId(`${id}-state`)).toHaveText(state)
  }
  await expect(page.getByTestId('set-face-1-key')).toHaveText('Saved (…1abc)')
  await expect(page.getByTestId('set-face-2-key')).toHaveText('Not set')
  await expect(page.getByTestId('set-face-1')).toContainText('Pune Plant (Dataviv)')
  await expect(page.getByTestId('set-email-source')).toHaveText('Set Here')
  await expect(page.getByTestId('set-scanner-source')).toHaveText('From .env')
  await expect(page.getByTestId('set-scanner-status')).toContainText('Working')
  await expect(page.getByTestId('set-messaging-status')).toContainText('WhatsApp Cloud API (Meta)')

  // backups: their state only
  const backup = page.getByTestId('set-backup')
  await expect(backup.getByTestId('set-backup-note')).toHaveText('The backup key and schedule are set on the server (docs/RUNBOOK).')
  await expect(backup).toContainText('Nightly backup OK')
  await expect(backup.getByTestId('health-backup-restore_check_due')).toBeVisible()
  await expect(backup.locator('input, select, textarea')).toHaveCount(0)

  expect(s.calls.filter((c) => c.method !== 'GET')).toEqual([])
  const r = await new AxeBuilder({ page }).include('[data-testid="sys-settings"]').withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  expect(r.violations.filter((v) => ['serious', 'critical'].includes(v.impact)).map((v) => v.id)).toEqual([])
})

test('each card loads on its own: an AI server that fails leaves the others working, and Try again loads it', async ({ page }) => {
  const s = await mockConsole(page)
  s.reply['GET /settings/ai'] = problem(503, 'unavailable', 'The AI server did not answer')
  await page.goto('/system?tab=settings')
  await expect(page.getByTestId('set-ai-load-error')).toContainText('The AI server did not answer')
  await expect(page.getByTestId('set-email-form')).toBeVisible()
  await expect(page.getByTestId('set-face-list')).toBeVisible()
  delete s.reply['GET /settings/ai']
  await page.getByTestId('set-ai-load-error').getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByTestId('set-ai-form')).toBeVisible()
})

test('AI Server: the address and the key save alone, Check asks the server again, a model saves on pick, refusals show where they belong', async ({ page }) => {
  const s = await mockConsole(page)
  await page.goto('/system?tab=settings&card=ai')
  await expect(page.getByTestId('set-ai')).toBeFocused()
  await expect(page.getByTestId('set-ai-save')).toBeDisabled()

  await page.getByTestId('set-ai-url').fill('ollama.local')
  await page.getByTestId('set-ai-save').click()
  await expect(page.locator('#set-ai-url-error')).toHaveText('The address must start with http:// or https://')
  await expect(page.getByTestId('set-ai-url')).toBeFocused()
  expect(s.last('PUT', '/settings/ai')).toBeFalsy()

  // a new address drops the saved key: said before the save
  await page.getByTestId('set-ai-url').fill('http://gpu-2.example.com:11434')
  await expect(page.getByTestId('set-ai-key-dropped')).toBeVisible()
  await page.getByTestId('set-ai-save').click()
  await expect.poll(lastBody(s, 'PUT', '/settings/ai')).toEqual({ url: 'http://gpu-2.example.com:11434' })
  await expect(page.getByTestId('set-ai-key-state')).toHaveText('Not set')

  await page.getByTestId('set-ai-key').fill('sk-new-key-9876')
  await page.getByTestId('set-ai-save').click()
  await expect.poll(lastBody(s, 'PUT', '/settings/ai')).toEqual({ api_key: 'sk-new-key-9876' })
  await expect(page.getByTestId('set-ai-key-state')).toHaveText('Saved (…9876)')
  await expect(page.getByTestId('set-ai-key')).toHaveValue('')

  const checked = page.waitForRequest((q) => q.method() === 'GET' && q.url().includes('/api/system/settings/ai?refresh=true'))
  await page.getByTestId('set-ai-check').click()
  await checked

  await page.getByTestId('set-ai-model-llama3.1:8b').click()
  await expect.poll(lastBody(s, 'PUT', '/settings/ai')).toEqual({ model: 'llama3.1:8b' })
  await expect(page.getByTestId('set-ai-active')).toContainText('llama3.1:8b')
  await expect(page.getByTestId('set-ai-model-nomic-embed-text:latest')).toBeDisabled()
  await page.getByTestId('set-ai-ocr-model').selectOption('qwen2.5vl:7b')
  await expect.poll(lastBody(s, 'PUT', '/settings/ai')).toEqual({ ocr_model: 'qwen2.5vl:7b' })

  s.reply['PUT /settings/ai'] = problem(400, 'bad_request', 'llama3.1:8b is not on the AI server')
  await page.getByTestId('set-ai-model-auto').click()
  await expect(page.getByTestId('set-ai-pick-error')).toHaveText('llama3.1:8b is not on the AI server')

  // the root's own sign-in password as the key: refused, on the key field
  s.reply['PUT /settings/ai'] = problem(422, 'validation_error', "That is your own sign-in password, not the AI server's API key. Your browser may have filled it in: clear the field, then type or paste the AI server's API key itself.")
  await page.getByTestId('set-ai-key').fill('my-own-password')
  await page.getByTestId('set-ai-save').click()
  await expect(page.locator('#set-ai-key-error')).toContainText('That is your own sign-in password')
  await expect(page.getByTestId('set-ai-key')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.getByTestId('set-ai-error')).toHaveCount(0)

  delete s.reply['PUT /settings/ai']
  await page.getByTestId('set-ai-test-run').click()
  await expect(page.getByTestId('set-ai-test')).toContainText('answered "OK"')
})

test('Face Models: a new secret is asked for first, then shown once with Copy; Check updates the state', async ({ page }) => {
  const s = await mockConsole(page)
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  await page.goto('/system?tab=settings&card=face')
  const row = page.getByTestId('set-face-2')
  await expect(row).toContainText('Not Answering')
  await expect(row).toContainText('Connection refused')
  await row.getByRole('button', { name: 'Check Dubai Model' }).click()
  await expect(row).toContainText('Online')
  await expect(row).not.toContainText('Connection refused')

  await row.getByRole('button', { name: 'New secret for Dubai Model' }).click()
  const ask = page.getByTestId('set-face-confirm')
  await expect(ask).toContainText('stops at once')
  await ask.getByTestId('set-face-confirm-ok').click()
  const shown = page.getByTestId('set-face-secret')
  await expect(shown.getByTestId('set-face-secret-value')).toHaveText('whsec-rotated-once-8e21d4')
  await expect(shown).toContainText("Put this in that model's ATTENDANCE_WEBHOOK_SECRET. It is not shown again.")
  await shown.getByTestId('set-face-secret-copy').click()
  await expect(page.getByText('Secret copied')).toBeVisible()
  await shown.getByRole('button', { name: 'Done' }).click()
  await expect(page.getByTestId('set-face-secret')).toHaveCount(0)
  await expect(page.getByText('whsec-rotated-once-8e21d4')).toHaveCount(0)
  expect(s.last('POST', '/settings/face-servers/2/secret')).toBeTruthy()
})

test('Email: the password stays when empty; a 400 "Nothing was saved" shows on the card, a 422 on its field; a test to a typed address; back to .env asks first', async ({ page }) => {
  const s = await mockConsole(page)
  await page.goto('/system?tab=settings&card=email')
  await expect(page.getByTestId('set-email-note')).toHaveText('Your own sign-in codes come by this email, so the server is checked before it is saved.')
  await page.getByTestId('set-email-security-ssl').check()
  await expect(page.getByTestId('set-email-port')).toHaveValue('465')

  s.reply['PUT /settings/email'] = problem(400, 'smtp_check_failed', 'The mail server refused the user name or password. Nothing was saved.')
  await page.getByTestId('set-email-save').click()
  await expect(page.getByTestId('set-email-error')).toHaveText('The mail server refused the user name or password. Nothing was saved.')
  expect(s.last('PUT', '/settings/email').body).toEqual({ host: 'smtp.example.com', port: 465, user: 'hr@example.com', from_name: 'HR Manager', security: 'ssl' })

  const words = 'Type the password for this server (a saved one is never sent to another)'
  s.reply['PUT /settings/email'] = problem(422, 'invalid', [{ loc: ['body', 'password'], msg: words, type: 'value_error' }], [{ field: 'password', message: words }])
  await page.getByTestId('set-email-host').fill('smtp.office365.com')
  await page.getByTestId('set-email-save').click()
  await expect(page.locator('#set-email-password-error')).toHaveText(words)
  await expect(page.getByTestId('set-email-password')).toBeFocused()
  await expect(page.getByTestId('set-email-error')).toHaveCount(0)

  delete s.reply['PUT /settings/email']
  await page.getByTestId('set-email-password').fill('app-password-1')
  await page.getByTestId('set-email-save').click()
  await expect.poll(() => s.last('PUT', '/settings/email')?.body?.password).toBe('app-password-1')
  await expect(page.getByTestId('set-email-host')).toHaveValue('smtp.office365.com')
  await expect(page.getByTestId('set-email-password')).toHaveValue('')

  await page.getByTestId('set-email-to').fill('not-an-email')
  await page.getByTestId('set-email-test-send').click()
  await expect(page.locator('#set-email-to-error')).toContainText('valid email')
  await page.getByTestId('set-email-to').fill('it@example.com')
  await page.getByTestId('set-email-test-send').click()
  await expect(page.getByTestId('set-email-result')).toContainText('Sent to it@example.com')
  expect(s.last('POST', '/settings/email/test').body).toEqual({ to: 'it@example.com' })

  await page.getByTestId('set-email-env').click()
  await page.getByTestId('set-email-env-confirm-ok').click()
  await expect(page.getByTestId('set-email-source')).toHaveText('From .env')
  expect(s.last('DELETE', '/settings/email')).toBeTruthy()
})

test('WhatsApp & SMS: the root saves the provider and its token (not HR\'s channel or events); a test goes to a typed +number', async ({ page }) => {
  const s = await mockConsole(page)
  await page.goto('/system?tab=settings&card=messaging')
  await page.locator('#msg-provider').selectOption('twilio')
  await page.locator('#msg-sid').fill('AC0123456789abcdef0123456789abcdef')
  await expect(page.getByTestId('msg-ttoken-state')).toHaveText('Not set')
  await page.getByTestId('msg-ttoken').fill('twilio-token-1234')
  await page.getByTestId('msg-save').click()
  await expect.poll(() => s.last('PUT', '/settings/messaging')?.body?.provider).toBe('twilio')
  const b = s.last('PUT', '/settings/messaging').body
  expect(b.twilio_token).toBe('twilio-token-1234')
  expect(b.twilio.account_sid).toBe('AC0123456789abcdef0123456789abcdef')
  for (const k of ['channel', 'events', 'meta_token']) expect(b).not.toHaveProperty(k)
  await expect(page.getByTestId('msg-ttoken-state')).toHaveText('Saved')
  await expect(page.getByTestId('msg-ttoken')).toHaveValue('')
  await expect(page.getByTestId('set-messaging-status')).toContainText('Twilio')

  s.reply['PUT /settings/messaging'] = problem(422, 'validation_error', 'Check the highlighted fields', [{ field: 'twilio.from_sms', message: 'Use digits only, 7 to 15 of them' }])
  await page.locator('#msg-fsms').fill('abc')
  await page.getByTestId('msg-save').click()
  await expect(page.locator('#msg-fsms-error')).toHaveText('Use digits only, 7 to 15 of them')
  await expect(page.locator('#msg-fsms')).toBeFocused()
  delete s.reply['PUT /settings/messaging']

  await page.getByTestId('set-msg-phone').fill('9876543210')
  await page.getByTestId('set-msg-send').click()
  await expect(page.locator('#set-msg-phone-error')).toHaveText('Type the number with its country code, like +919876543210')
  expect(s.last('POST', '/settings/messaging/test')).toBeFalsy()
  const words = 'Type the number with its country code, like +919876543210'
  s.reply['POST /settings/messaging/test'] = problem(422, 'invalid', [{ loc: ['body', 'phone'], msg: words, type: 'value_error' }], [{ field: 'phone', message: words }])
  await page.getByTestId('set-msg-phone').fill('+91 98765 43210')
  await page.getByTestId('set-msg-send').click()
  await expect(page.locator('#set-msg-phone-error')).toHaveText(words)
  delete s.reply['POST /settings/messaging/test']
  await page.getByTestId('set-msg-phone').fill('+919876543210')
  await page.getByTestId('set-msg-send').click()
  await expect(page.getByTestId('set-msg-result')).toContainText('Sent: test by WhatsApp')
  expect(s.last('POST', '/settings/messaging/test').body).toEqual({ phone: '+919876543210' })
})

test('WhatsApp link: the root copies the address, makes a new verify token after asking, saves the app secret (never shown)', async ({ page }) => {
  const s = await mockConsole(page)
  await page.goto('/system?tab=settings&card=messaging')
  const link = page.getByTestId('set-wa-link')
  await expect(link.getByTestId('set-wa-webhook')).toHaveValue('https://hrms.example/api/messaging/whatsapp/webhook')
  await expect(link.getByTestId('set-wa-token')).toHaveValue('tok-1')
  await link.getByTestId('set-wa-new-token').click()
  await expect(page.getByTestId('set-wa-token-confirm')).toBeVisible()
  await page.getByTestId('set-wa-new-token-yes').click()
  await expect(link.getByTestId('set-wa-token')).toHaveValue('tok-2')
  expect(s.last('PUT', '/settings/whatsapp-link').body).toEqual({ new_verify_token: true })

  await expect(link.getByTestId('set-wa-secret-state')).toHaveText('Not set')
  await link.getByTestId('set-wa-secret-save').click()
  await expect(page.locator('#set-wa-secret-error')).toHaveText('Paste the app secret')
  await expect(page.locator('#set-wa-secret')).toBeFocused()
  await page.locator('#set-wa-secret').fill('meta-app-secret')
  await link.getByTestId('set-wa-secret-save').click()
  await expect(link.getByTestId('set-wa-secret-state')).toHaveText('Saved')
  await expect(page.locator('#set-wa-secret')).toHaveValue('')
  expect(s.last('PUT', '/settings/whatsapp-link').body).toEqual({ app_secret: 'meta-app-secret' })
})

test('Alerts to IT and Virus Scan: each choice saves what it says; a scanner that does not answer is not saved; turning it off asks first', async ({ page }) => {
  const s = await mockConsole(page, { alerts: { it_email: '', source: 'env', env_it_email: '', email_ready: false } })
  await page.goto('/system?tab=settings&card=alerts')
  await expect(page.getByTestId('set-alerts-choice-env')).toBeChecked()
  await expect(page.getByTestId('set-alerts-no-email')).toBeVisible()
  await page.getByTestId('set-alerts-no-email').getByRole('button', { name: 'Set Up Email (SMTP)' }).click()
  await expect(page.getByTestId('set-email')).toBeFocused()

  await page.getByTestId('set-alerts-choice-email').check()
  await page.getByTestId('set-alerts-save').click()
  await expect(page.locator('#set-alerts-email-error')).toHaveText("Type IT's email address")
  await page.getByTestId('set-alerts-email').fill('it@example.com')
  await page.getByTestId('set-alerts-save').click()
  await expect.poll(lastBody(s, 'PUT', '/settings/alerts')).toEqual({ it_email: 'it@example.com' })
  await expect(page.getByTestId('set-alerts-status')).toContainText('Emailed to IT')
  await page.getByTestId('set-alerts-choice-app').check()
  await page.getByTestId('set-alerts-save').click()
  await expect.poll(lastBody(s, 'PUT', '/settings/alerts')).toEqual({ it_email: null })
  await expect(page.getByTestId('set-alerts-status')).toContainText('In the App Only')
  await page.getByTestId('set-alerts-choice-env').check()
  await page.getByTestId('set-alerts-save').click()
  await expect.poll(lastBody(s, 'PUT', '/settings/alerts')).toEqual({ use_env: true })

  s.reply['PUT /settings/scanner'] = problem(400, 'scanner_check_failed', 'The virus scanner at clamav-2:3310 did not answer. Nothing was saved.')
  await page.getByTestId('set-scan-host').fill('clamav-2')
  await page.getByTestId('set-scanner-save').click()
  await expect(page.getByTestId('set-scanner-error')).toHaveText('The virus scanner at clamav-2:3310 did not answer. Nothing was saved.')
  delete s.reply['PUT /settings/scanner']
  await page.getByTestId('set-scanner-save').click()
  await expect.poll(lastBody(s, 'PUT', '/settings/scanner')).toEqual({ host: 'clamav-2', port: 3310 })
  await expect(page.getByTestId('set-scanner-source')).toHaveText('Set Here')

  await page.getByTestId('set-scanner-off').click()
  await expect(page.getByTestId('set-scanner-confirm')).toContainText('no longer checked for viruses')
  await page.getByTestId('set-scanner-confirm-ok').click()
  await expect.poll(lastBody(s, 'PUT', '/settings/scanner')).toEqual({ host: '', port: 3310 })
  await expect(page.getByTestId('set-scanner-status')).toContainText('Off')
  await page.getByTestId('set-scanner-env').click()
  await page.getByTestId('set-scanner-confirm-ok').click()
  await expect.poll(lastBody(s, 'PUT', '/settings/scanner')).toEqual({ use_env: true })
  await expect(page.getByTestId('set-scanner-source')).toHaveText('From .env')
})

test('Overview: the alerts_off and backup issues open Settings at their card', async ({ page }) => {
  await mockConsole(page)
  // the AI card above answers late: the opened card must stay in view when it grows
  await page.route(/\/api\/system\/settings\/ai(\?|$)/, async (route) => { await new Promise((r) => setTimeout(r, 1500)); await route.fallback() })
  await page.goto('/system')
  await expect(page.getByTestId('ov-open-alerts_off-sys')).toHaveText('Open Settings')
  await page.getByTestId('ov-open-alerts_off-sys').click()
  await expect(page).toHaveURL(/[?&]tab=settings&card=alerts/)
  await expect(page.getByTestId('sys-tab-settings')).toHaveAttribute('aria-current', 'page')
  await expect(page.getByTestId('set-alerts')).toBeFocused()
  await expect(page.getByTestId('set-ai-form')).toBeAttached()
  await expect(page.getByTestId('set-alerts')).toBeInViewport()
  await page.getByTestId('sys-tab-overview').click()
  await page.getByTestId('ov-open-backup_failed-sys').click()
  await expect(page.getByTestId('set-backup')).toBeFocused()
})

// ── HR, on the stack: its own choices still save; the servers are read-only

test('HR: AI Settings shows the model in use read-only with the note; a chat feature switch still saves', async ({ page, loginAs }) => {
  test.setTimeout(120_000)
  await loginAs('admin', '/llm-query')
  await page.getByRole('button', { name: 'AI settings' }).click()
  const box = page.getByTestId('ai-settings')
  await expect(box.getByTestId('ai-managed')).toHaveText(NOTE, { timeout: 60_000 })
  await expect(box.getByTestId('ai-active').or(box.getByTestId('ai-error'))).toBeVisible()
  await expect(box.locator('input, select')).toHaveCount(0)
  await expect(box.getByRole('radiogroup')).toHaveCount(0)
  const sw = box.getByTestId('ai-feature-voice')
  const was = await sw.getAttribute('aria-checked')
  for (const want of [was !== 'true', was === 'true']) {
    const put = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/ai/settings' && r.request().method() === 'PUT')
    await sw.click()
    const r = await put
    expect(r.status()).toBe(200)
    expect(r.request().postDataJSON()).toEqual({ voice: want })
    await expect(sw).toHaveAttribute('aria-checked', String(want))
  }
})

test('HR: Messaging shows the provider read-only with the note; the channel and events still save', async ({ page, loginAs }) => {
  const admin = await apiAs('admin')
  const before = await (await admin.get('/api/messaging/settings')).json()
  try {
    await loginAs('admin', '/messaging')
    await expect(page.getByTestId('msg-status')).toBeVisible()
    await expect(page.getByTestId('msg-managed')).toHaveText(NOTE)
    await expect(page.getByTestId('msg-provider-state')).toHaveText({ test: 'Test Mode', meta: 'WhatsApp Cloud API (Meta)', twilio: 'Twilio', off: 'Off' }[before.provider])
    await expect(page.locator('#msg-provider, #msg-mtoken, #msg-ttoken, #msg-smsvia, [data-testid="msg-dlt-download"]')).toHaveCount(0)
    const ev = Object.keys(before.event_labels)[0]
    await page.getByTestId(`msg-event-${ev}`).setChecked(!before.events[ev])
    await page.locator('#msg-channel').selectOption(before.channel === 'sms' ? 'whatsapp' : 'sms')
    const put = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/messaging/settings' && r.request().method() === 'PUT')
    await page.getByTestId('msg-save').click()
    const r = await put
    expect(r.status()).toBe(200)
    const body = r.request().postDataJSON()
    expect(Object.keys(body).sort()).toEqual(['channel', 'events'])
    expect(body.events[ev]).toBe(!before.events[ev])
    await expect(page.getByText('Messaging settings saved')).toBeVisible()
  } finally {
    await admin.put('/api/messaging/settings', { data: { channel: before.channel, events: before.events } })
    await admin.dispose()
  }
})

test('HR: WhatsApp Self-Service shows the link\'s state with the note, no token or secret field; HR\'s own settings still save', async ({ page, loginAs }) => {
  await loginAs('admin', '/messaging')
  await page.getByRole('tab', { name: 'Self-service' }).click()
  await expect(page.getByTestId('wa-setup')).toBeVisible()
  await expect(page.getByTestId('wa-managed')).toHaveText(NOTE)
  await expect(page.getByTestId('wa-link-state')).toContainText('Meta:')
  await expect(page.locator('#wa-meta-app_secret, [data-testid="wa-verify-token"], [data-testid="wa-meta-webhook"]')).toHaveCount(0)
  const put = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/messaging/self-service' && r.request().method() === 'PUT')
  await page.getByTestId('wa-set-save').click()
  const r = await put
  expect(r.status()).toBe(200)
  expect(r.request().postDataJSON()).not.toHaveProperty('app_secret')
})

test('HR: Devices → Face Models is read-only, with the note and Check Now', async ({ page, loginAs }) => {
  await loginAs('admin', '/devices?tab=servers')
  await expect(page.getByTestId('face-managed')).toHaveText(NOTE)
  await expect(page.getByTestId('face-models').or(page.getByTestId('face-models-empty'))).toBeVisible()
  await expect(page.getByRole('button', { name: /^(Add Face Model|Make .+ the default|New secret for )/ })).toHaveCount(0)
  // the model's own name, URL and key stay the root's (§78's video gateway sign-in, #gw-*, is Group HR's)
  await expect(page.locator('#srv-name, #srv-url, #srv-key, input[type="password"]:not([id^="gw-"])')).toHaveCount(0)
  await expect(page.locator('[data-testid="face-models"] button[aria-label^="Edit "]')).toHaveCount(0)
  await expect(page.getByTestId('face-check')).toHaveText('Check Now')
})

test('on a phone the Settings tab fits; the jump links scroll sideways; fields and buttons are 44 px; HR Messaging fits too @mobile', async ({ page, loginAs }) => {
  await mockConsole(page)
  await page.goto('/system?tab=settings')
  await expect(page.getByTestId('set-ai-form')).toBeVisible()
  const width = page.viewportSize().width
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
  for (const id of ['set-ai-url', 'set-ai-key', 'set-ai-save', 'set-email-host', 'set-email-save', 'set-msg-phone', 'set-alerts-save', 'set-face-add', 'set-jump-ai']) {
    const box = await page.getByTestId(id).boundingBox()
    expect(box.height, id).toBeGreaterThanOrEqual(44)
    expect(box.x + box.width, id).toBeLessThanOrEqual(width + 1)
  }
  await page.getByTestId('set-jump-backup').click()
  await expect(page.getByTestId('set-backup')).toBeFocused()

  await loginAs('admin', '/messaging')
  await expect(page.getByTestId('msg-status')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
})
