// Roadmap 29: HR's other tabs: templates, hiring settings and the careers logo, channel accounts (a saved secret
// stays masked and kept), e-mail-in by an uploaded .eml, referrals, the talent pool, and every report card.
import { test, expect, apiAs, SIGNATURE } from './fixtures.js'
import { ENTITY, tag, newPhone, makePdf, openVacancy, closeVacancy, hrApplicant, findApplicant, storedSecretIs } from './recruit.js'

const TAG = tag()
const OTHER = 3                                                    // Nexora IT: its channel accounts and logo are ours to change
let admin
const s = {}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const v = await openVacancy(admin, `AD${TAG}`, { questions: [] })
  s.vacancyId = v.id
  s.code = v.code
  s.title = v.title
  s.settings = await (await admin.get('/api/recruit/settings')).json()
})

test.afterAll(async () => {
  const keep = ['pool_months', 'application_months', 'deletion_notice_hours', 'assistant_name', 'meera_knockout', 'consent_version',
    'referral_wait_days', 'low_confidence', 'chat_per_hour']
  if (s.settings) await admin.put('/api/recruit/settings', { data: Object.fromEntries(keep.map((k) => [k, s.settings[k]])) }).catch(() => {})
  await admin.put(`/api/recruit/channels/accounts/naukri?entity_id=${OTHER}`, { data: { enabled: false, config: {} } }).catch(() => {})
  if (s.templateId) await admin.post(`/api/recruit/templates/${s.templateId}/archive`).catch(() => {})
  await closeVacancy(admin, s.vacancyId)
  await admin.dispose()
})

test('Templates: one is made, then edited', async ({ page, loginAs }) => {
  const name = `Fitter standard ${TAG}`
  await loginAs('admin', '/hiring/templates')
  await expect(page.getByTestId('hiring-tab-templates')).toHaveAttribute('aria-current', 'page')
  await page.getByTestId('template-new').click()
  await expect(page.getByTestId('template-form')).toBeVisible()
  await page.getByTestId('template-save').click()
  await expect(page.locator('#tf-name')).toHaveAttribute('aria-invalid', 'true')      // a name first
  await page.locator('#tf-name').fill(name)
  await page.locator('#tf-designation').fill(`Fitter ${TAG}`)
  await page.locator('#tf-description').fill('Fits and aligns machine parts.')
  await page.getByTestId('question-add').click()
  await page.locator('#tf-q-0-text').fill('Can you read a drawing?')
  await page.getByTestId('skill-add').click()
  await page.locator('#tf-sk-0-name').fill('Fitting')
  await page.getByTestId('template-save').click()
  const row = page.getByTestId('template-row').filter({ hasText: name })
  await expect(row).toBeVisible()
  await expect(row.locator('td').nth(2)).toHaveText('1')
  await expect(row.locator('td').nth(3)).toHaveText('1')
  const list = await (await admin.get('/api/recruit/templates')).json()
  s.templateId = list.find((t) => t.name === name).id
  // edit: a new name and a second skill
  await page.getByRole('button', { name: `Edit ${name}` }).click()
  await expect(page.locator('#tf-name')).toHaveValue(name)
  await expect(page.locator('#tf-q-0-text')).toHaveValue('Can you read a drawing?')
  await page.locator('#tf-name').fill(`${name} v2`)
  await page.getByTestId('skill-add').click()
  await page.locator('#tf-sk-1-name').fill('Alignment')
  await page.getByTestId('template-save').click()
  const row2 = page.getByTestId('template-row').filter({ hasText: `${name} v2` })
  await expect(row2).toBeVisible()
  await expect(row2.locator('td').nth(3)).toHaveText('2')
  const t = (await (await admin.get('/api/recruit/templates')).json()).find((x) => x.id === s.templateId)
  expect(t.name).toBe(`${name} v2`)
  expect(t.skills.map((x) => x.name)).toEqual(['Fitting', 'Alignment'])
  // archived: gone from the list
  await page.getByRole('button', { name: `Archive ${name} v2` }).click()
  await expect(row2).toBeHidden()
})

test('Hiring settings save; a careers logo is uploaded and shown', async ({ page, loginAs, browser }) => {
  await loginAs('admin', '/hiring/settings')
  await expect(page.getByTestId('hiring-settings')).toBeVisible()
  await expect(page.locator('#hs-chat_per_hour')).toHaveValue(String(s.settings.chat_per_hour))
  const next = s.settings.chat_per_hour + 1
  await page.locator('#hs-chat_per_hour').fill(String(next))
  await page.locator('#hs-referral_wait_days').fill('0')
  await page.getByTestId('hs-save').click()
  await expect(page.getByText('Hiring settings saved')).toBeVisible()
  await page.reload()
  await expect(page.locator('#hs-chat_per_hour')).toHaveValue(String(next))
  await expect(page.locator('#hs-referral_wait_days')).toHaveValue('0')
  // put them back in the form
  await page.locator('#hs-chat_per_hour').fill(String(s.settings.chat_per_hour))
  await page.locator('#hs-referral_wait_days').fill(String(s.settings.referral_wait_days))
  await page.getByTestId('hs-save').click()
  await expect(page.getByText('Hiring settings saved')).toBeVisible()
  const back = await (await admin.get('/api/recruit/settings')).json()
  expect(back.chat_per_hour).toBe(s.settings.chat_per_hour)
  // a wrong file is refused, a PNG is kept
  await expect(page.getByTestId('hs-logos')).toBeVisible()
  await page.getByTestId(`hs-logo-${OTHER}`).setInputFiles({ name: 'logo.png', mimeType: 'image/png', buffer: Buffer.from('not an image') })
  await expect(page.getByText(/PNG, JPG or WebP image up to 2 MB/).last()).toBeVisible()
  const png = Buffer.from(SIGNATURE.split(',')[1], 'base64')
  await page.getByTestId(`hs-logo-${OTHER}`).setInputFiles({ name: 'logo.png', mimeType: 'image/png', buffer: png })
  await expect(page.getByText('Logo saved')).toBeVisible()
  const ctx = await browser.newContext()
  const pub = await ctx.newPage()
  const got = await pub.request.get(`/api/public/careers/${OTHER}/logo`)
  expect(got.status()).toBe(200)
  expect(got.headers()['content-type']).toContain('image/png')
  await pub.goto(`/careers/${OTHER}`)
  const logo = pub.getByTestId('careers-logo')
  await expect(logo).toBeVisible()
  expect(await logo.evaluate((img) => img.naturalWidth)).toBeGreaterThan(0)
  await ctx.close()
})

// Channels crashed when opened directly (the accounts query waits for the companies: isLoading vs isPending);
// fixed in Channels.jsx, needs a redeploy. Until then: the companies are loaded by Settings first, then the tab.
async function openChannels(page, loginAs) {
  await loginAs('admin', '/hiring/settings')
  await expect(page.getByTestId('hs-logos')).toBeVisible()
  await page.getByTestId('hiring-tab-channels').click()
  await expect(page.getByTestId('channels-page')).toBeVisible()
}

test('Channels opens straight from its address', async ({ page, loginAs }) => {
  await loginAs('admin', '/hiring/channels')
  await expect(page.getByTestId('channel-account-naukri')).toBeVisible()
})

test('Channels: an account is saved, its secret comes back masked and is kept on the next save', async ({ page, loginAs }) => {
  const key = `k-${TAG}-${Math.random().toString(36).slice(2)}`
  await openChannels(page, loginAs)
  await page.getByTestId('channels-entity').selectOption(String(OTHER))
  const card = page.getByTestId('channel-account-naukri')
  await expect(card).toBeVisible()
  await card.getByTestId('acc-naukri-enabled').check()
  await page.locator('#acc-naukri-api_key').fill(key)
  await page.locator('#acc-naukri-account_id').fill(`acct-${TAG}`)
  await card.getByTestId('acc-naukri-save').click()
  await expect(page.getByText('Naukri saved')).toBeVisible()
  await expect(page.locator('#acc-naukri-api_key')).toHaveValue('***')
  await expect(card).toContainText('Saved. Leave *** to keep it')
  // the next save leaves *** and changes the account id: the key stays
  await openChannels(page, loginAs)
  await page.getByTestId('channels-entity').selectOption(String(OTHER))
  await expect(page.locator('#acc-naukri-api_key')).toHaveValue('***')
  await expect(page.locator('#acc-naukri-account_id')).toHaveValue(`acct-${TAG}`)
  await page.locator('#acc-naukri-account_id').fill(`acct-${TAG}-2`)
  await card.getByTestId('acc-naukri-save').click()
  await expect(page.locator('#acc-naukri-account_id')).toHaveValue(`acct-${TAG}-2`)
  await expect(page.locator('#acc-naukri-api_key')).toHaveValue('***')
  const accs = await (await admin.get(`/api/recruit/channels/accounts?entity_id=${OTHER}`)).json()
  const nk = (Array.isArray(accs) ? accs : accs.accounts || accs.items).find((a) => a.channel === 'naukri')
  expect(nk.config.api_key).toBe('***')                              // never sent back
  expect(nk.config.account_id).toBe(`acct-${TAG}-2`)
  if (process.env.E2E_DB_CONTAINER) expect(storedSecretIs(OTHER, 'naukri', 'api_key', key), 'the sealed key is the one typed first').toBe(true)
})

function eml({ from, subject, body, pdf, file }) {
  const b = `b-${TAG}`
  return Buffer.from([
    `From: ${from}`, 'To: jobs@example.com', `Subject: ${subject}`, `Message-ID: <${TAG}.${Date.now()}@example.com>`,
    'MIME-Version: 1.0', `Content-Type: multipart/mixed; boundary="${b}"`, '',
    `--${b}`, 'Content-Type: text/plain; charset=utf-8', '', body, '',
    `--${b}`, `Content-Type: application/pdf; name="${file}"`, `Content-Disposition: attachment; filename="${file}"`,
    'Content-Transfer-Encoding: base64', '', pdf.toString('base64').replace(/.{76}/g, '$&\r\n'), '',
    `--${b}--`, '',
  ].join('\r\n'))
}

test('E-mail-in: an uploaded .eml with the vacancy code becomes an applicant; one without is skipped', async ({ page, loginAs }) => {
  const who = `Farhan ${TAG} Shaikh`
  const mail = `farhan.${TAG}@example.com`
  await openChannels(page, loginAs)
  await page.getByTestId('channels-entity').selectOption(String(ENTITY))
  const input = page.getByTestId('mail-upload-input')
  await input.setInputFiles({ name: `cv-${TAG}.eml`, mimeType: 'message/rfc822', buffer: eml({
    from: `${who} <${mail}>`, subject: `Application for ${s.code} welder`, body: `Please find my CV. Phone ${newPhone()}`,
    pdf: makePdf(['Curriculum', who, 'MIG welder, 5 years']), file: `farhan-${TAG}.pdf`,
  }) })
  const row = page.getByTestId('mail-row').filter({ hasText: `Application for ${s.code}` })
  await expect(row).toBeVisible()
  await expect(row).toContainText('Made an applicant')
  await expect(row.getByRole('link', { name: /Applicant #\d+/ })).toBeVisible()
  await expect(row.getByRole('link', { name: `Vacancy #${s.vacancyId}` })).toBeVisible()
  const a = await findApplicant(admin, who)
  expect(a?.email).toBe(mail)
  // no code: skipped, with the reason
  await input.setInputFiles({ name: `other-${TAG}.eml`, mimeType: 'message/rfc822', buffer: eml({
    from: `x${TAG}@example.com`, subject: `Hello ${TAG}`, body: 'Any job?', pdf: makePdf(['CV']), file: 'cv.pdf',
  }) })
  const row2 = page.getByTestId('mail-row').filter({ hasText: `Hello ${TAG}` })
  await expect(row2).toBeVisible()
  await expect(row2).toContainText('No vacancy tag')
})

test('Referrals: an employee\'s referral shows for HR, filtered by job, and is closed', async ({ page, loginAs }) => {
  const alice = await apiAs('alice')
  const who = `Deepak ${TAG} Jain`
  const r = await alice.post('/api/recruit/channels/referrals', { multipart: { vacancy_id: String(s.vacancyId), name: who, phone: newPhone(), note: `Good welder (${TAG})` } })
  expect(r.ok(), await r.text()).toBeTruthy()
  await alice.dispose()
  await loginAs('admin', '/hiring/referrals')
  await expect(page.getByTestId('referrals-page')).toBeVisible()
  await page.getByTestId('ref-vacancy-filter').selectOption(String(s.vacancyId))
  const row = page.getByTestId('ref-row').filter({ hasText: who })
  await expect(row).toBeVisible()
  await expect(page.getByTestId('ref-row')).toHaveCount(1)
  await expect(row).toContainText('Alice')
  await expect(row).toContainText(s.code)
  await expect(row).toContainText(`Good welder (${TAG})`)
  await expect(row).toContainText(/Submitted|In process/)
  await row.getByTestId('ref-close').click()
  await expect(page.getByTestId('ref-close-confirm')).toBeVisible()
  await page.getByTestId('ref-close-confirm').getByRole('button', { name: 'Close it' }).click()
  await expect(row).toContainText('Closed')
  await expect(row.getByTestId('ref-close')).toHaveCount(0)
  await page.getByTestId('ref-status-filter').selectOption('closed')
  await expect(page.getByTestId('ref-row').filter({ hasText: who })).toBeVisible()
})

test('Talent pool: a search finds past applicants; only those who agreed can be invited', async ({ page, loginAs }) => {
  const word = `Brazing${TAG}`
  const yes = await hrApplicant(admin, { name: `Pool ${TAG} Yes`, phone: newPhone(), pool_consent: true, skills: [word, 'TIG welding'], experience_years: 4 })
  const no = await hrApplicant(admin, { name: `Pool ${TAG} No`, phone: newPhone(), pool_consent: false, skills: [word] })
  await loginAs('admin', '/hiring/pool')
  await expect(page.getByTestId('pool-search')).toBeVisible()
  await page.getByTestId('pool-search-go').click()
  await expect(page.locator('#tp-q')).toHaveAttribute('aria-invalid', 'true')          // a vacancy or words first
  await page.getByTestId('pool-q').fill(word)
  await page.getByTestId('pool-search-go').click()
  const rYes = page.getByTestId('pool-result').filter({ hasText: yes.applicant.name })
  const rNo = page.getByTestId('pool-result').filter({ hasText: no.applicant.name })
  await expect(rYes).toBeVisible({ timeout: 30_000 })
  await expect(rNo).toBeVisible()
  await expect(rYes.getByTestId('pool-consent')).toHaveText('Agreed to contact')
  await expect(rNo.getByTestId('pool-consent')).toHaveText('No consent')
  await expect(rNo.getByRole('checkbox')).toBeDisabled()
  await rYes.getByRole('checkbox', { name: `Select ${yes.applicant.name}` }).check()
  await page.getByTestId('pool-invite-to').selectOption(String(s.vacancyId))
  await page.getByTestId('pool-invite').click()
  await expect(page.getByTestId('pool-invite-result')).toContainText(`Sent to 1: ${yes.applicant.name}`)
  const log = await (await admin.get('/api/messaging/log')).json()
  expect(log.some((m) => String(m.to).endsWith(yes.applicant.phone.slice(-4)))).toBeTruthy()
})

test('Reports: every card loads and gives its CSV', async ({ page, loginAs }) => {
  await loginAs('admin', '/hiring/reports')
  await expect(page.getByTestId('reports-page')).toBeVisible()
  await page.getByTestId('report-from').fill('2026-01-01')
  for (const name of ['funnel', 'time-to-hire', 'offers', 'sources', 'cost', 'interviewers']) {
    const card = page.getByTestId(`report-${name}`)
    await expect(card, name).toBeVisible()
    await expect(card.getByRole('alert'), `${name} has no error`).toHaveCount(0)
    const [dl] = await Promise.all([page.waitForEvent('download'), page.getByTestId(`report-csv-${name}`).click()])
    expect(dl.suggestedFilename(), name).toMatch(/\.csv$/)
    const text = Buffer.concat(await (await dl.createReadStream()).toArray()).toString('utf8')
    expect(text.trim().split('\n')[0].split(',').length, `${name} has a header row`).toBeGreaterThan(1)
  }
  await expect(page.getByTestId('report-sources')).toContainText(/E-mail|Referral|Careers|Meera|WhatsApp/)
  const load = await (await admin.get('/api/recruit/reports/interviewers?from=2026-01-01')).json()
  await expect(page.getByTestId('report-interviewers'))      // interviews come from other specs; none is fine
    .toContainText(load.rows.length ? load.rows[0].name : 'No interviews in this period')
})
