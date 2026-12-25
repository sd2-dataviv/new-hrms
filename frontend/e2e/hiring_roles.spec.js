// Roadmap 29: a manager raises a requisition and HR approves it and makes the vacancy; an employee sees internal
// jobs and refers someone (no Hiring area); a walk-in drive gives a token, checks it in at the gate, and the
// candidate's token page shows the number and the QR.
import { test, expect, apiAs, apiLogin, openMenu } from './fixtures.js'
import { SITE, tag, newPhone, openVacancy, closeVacancy } from './recruit.js'

const TAG = tag()
let admin, vac
const made = { vacancies: [] }

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  vac = await openVacancy(admin, TAG)
  made.vacancies.push(vac.id)
})

test.afterAll(async () => {
  for (const id of made.vacancies) await closeVacancy(admin, id)
  if (made.drive) await admin.put(`/api/recruit/interviews/drives/${made.drive}`, { data: { status: 'cancelled' } }).catch(() => {})
  await admin.dispose()
})

test('a manager raises a requisition; HR approves it and makes the vacancy', async ({ page, loginAs, browser }) => {
  const designation = `Fitter ${TAG}`
  await loginAs('carol', '/hiring/requisitions')
  await expect(page.getByTestId('hiring-tab-requisitions')).toHaveAttribute('aria-current', 'page')
  await expect(page.getByTestId('hiring-tab-conversations')).toHaveCount(0)            // HR-only tabs stay hidden
  await page.getByTestId('req-new').click()
  await expect(page.getByTestId('req-form')).toBeVisible()
  await page.locator('#rq-location_id').selectOption(String(SITE))
  await page.locator('#rq-designation').fill(designation)
  await page.locator('#rq-headcount').fill('2')
  await page.locator('#rq-justification').fill(`Second shift on the press line (${TAG})`)
  await page.getByTestId('req-jd').fill(`Sets and runs the power press on the second shift (${TAG}).`)   // §70: a new position
  await page.getByTestId('req-save-submit').click()
  await expect(page.getByTestId('req-form')).toBeHidden()
  const mine = page.getByTestId('req-row').filter({ hasText: designation })
  await expect(mine.getByTestId('req-status')).toContainText(/pending/i)
  await expect(mine.getByTestId('req-approve')).toHaveCount(0)                         // not the manager's to approve

  const ctx = await browser.newContext()
  const hr = await ctx.newPage()
  const s = await apiLogin('admin')
  await hr.addInitScript((x) => {
    localStorage.setItem('token', x.token)
    localStorage.setItem('refresh_token', x.refresh)
    localStorage.setItem('user', JSON.stringify(x.user))
  }, s)
  await hr.goto('/hiring/requisitions')
  const row = hr.getByTestId('req-row').filter({ hasText: designation })
  await row.getByTestId('req-approve').click()
  await hr.getByTestId('req-act-ok').click()
  await expect(row.getByTestId('req-status')).toContainText(/approved/i)
  await row.getByTestId('req-make-vacancy-btn').click()
  await expect(hr.getByTestId('req-make-vacancy')).toBeVisible()
  await hr.locator('input#mv-title').fill(`${designation} (press line)`)
  await hr.getByTestId('req-make-vacancy-ok').click()
  await expect(hr).toHaveURL(/\/hiring\/vacancies\/\d+\/edit$/)
  made.vacancies.push(Number(hr.url().match(/vacancies\/(\d+)/)[1]))
  await expect(hr.getByTestId('vacancy-form')).toBeVisible()
  await expect(hr.locator('#vf-designation')).toHaveValue(designation)
  await expect(hr.locator('#vf-openings')).toHaveValue('2')
  await ctx.close()

  await page.reload()
  await expect(page.getByTestId('req-row').filter({ hasText: designation }).getByTestId('req-status')).toContainText(/approved|filled|done/i)
})

test('an employee sees internal jobs, refers a friend and sees the referral; no Hiring area', async ({ page, loginAs }) => {
  const friend = `Kiran ${TAG} More`
  await loginAs('alice', '/jobs')
  await expect(page.getByTestId('jobs-page')).toBeVisible()
  const job = page.getByTestId('ref-job').filter({ hasText: vac.title })
  await expect(job).toBeVisible()
  await expect(job.getByTestId('ref-job-bonus')).toContainText('3,000')
  await job.getByTestId('ref-open-form').click()
  await job.getByTestId('ref-send').click()
  await expect(job.locator('[aria-invalid="true"]').first()).toBeVisible()           // a name is needed
  await job.getByTestId('ref-name').fill(friend)
  await job.getByTestId('ref-phone').fill(newPhone())
  await job.getByTestId('ref-send').click()
  await expect(job.getByTestId('ref-form')).toBeHidden()
  await expect(page.getByTestId('ref-mine-row').filter({ hasText: friend })).toContainText(vac.title)
  // no Hiring for an employee
  await openMenu(page)
  await expect(page.locator('a[href="/hiring"]')).toHaveCount(0)
  await page.goto('/hiring/vacancies')
  await expect(page).not.toHaveURL(/\/hiring/)
  const asAlice = await apiAs('alice')
  expect((await asAlice.get('/api/recruit/vacancies')).status()).toBe(403)
  await asAlice.dispose()
  // their own interviews page loads (empty)
  await page.goto('/my-interviews')
  await expect(page.getByTestId('interviews-page')).toBeVisible()
  // HR sees the referral in the pipeline
  const pipe = await (await admin.get(`/api/recruit/vacancies/${vac.id}/pipeline`)).json()
  expect(Object.values(pipe.stages).flat().some((c) => c.name === friend && c.source === 'referral')).toBeTruthy()
})

test('walk-in drive: a token for a new walk-in, gate check-in by code, the public token page', async ({ page, loginAs, browser }) => {
  const who = `Walkin ${TAG} Shinde`
  await loginAs('admin', '/hiring/drives')
  await expect(page.getByTestId('drives-page')).toBeVisible()
  await page.getByTestId('drive-new').click()
  await expect(page.getByTestId('drive-dialog')).toBeVisible()
  await page.getByTestId('drive-site').selectOption(String(SITE))
  await page.getByTestId('drive-title').fill(`Welders walk-in ${TAG}`)
  await page.getByTestId('drive-vacancies').getByLabel(new RegExp(vac.title)).check()
  await page.getByTestId('drive-save').click()
  await expect(page.getByTestId('drive-page')).toBeVisible()
  made.drive = Number(page.url().match(/drives\/(\d+)/)[1])

  await page.getByTestId('drive-issue').click()
  await expect(page.getByTestId('token-dialog')).toBeVisible()
  await page.getByTestId('token-way-new').check()
  await page.getByTestId('token-name').fill(who)
  await page.getByTestId('token-phone').fill(newPhone())
  await page.getByTestId('token-consent').check()
  await page.getByTestId('token-vacancy').selectOption(String(vac.id))
  await page.getByTestId('token-save').click()
  const madeTok = page.getByTestId('token-made')
  await expect(madeTok).toBeVisible()
  const number = (await madeTok.locator('p.text-5xl').textContent()).replace('#', '').trim()
  const code = (await madeTok.locator('.font-mono').textContent()).trim()
  expect(code.length).toBeGreaterThanOrEqual(4)
  await madeTok.getByRole('button', { name: 'Done' }).click()
  await expect(page.getByTestId('drive-token-row').filter({ hasText: who })).toBeVisible()

  await page.getByTestId('drive-checkin-code').fill(code)
  await page.getByTestId('drive-checkin-go').click()
  await expect(page.getByTestId('drive-checkin-result')).toContainText(`#${number}`)
  await expect(page.getByTestId('drive-checkin-result')).toContainText('checked in')

  const ctx = await browser.newContext()
  const pub = await ctx.newPage()
  await pub.goto(`/interview/token/${code}`)
  await expect(pub.getByTestId('drive-token-number')).toHaveText(number)
  await expect(pub.getByTestId('drive-token-code')).toHaveText(code)
  const qr = pub.getByTestId('drive-token-qr')
  await expect(qr).toBeVisible()
  await expect.poll(() => qr.evaluate((img) => img.naturalWidth)).toBeGreaterThan(0)
  await ctx.close()
})
