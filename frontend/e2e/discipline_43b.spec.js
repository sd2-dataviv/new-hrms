// 43 B smoke: a manager raises a case (status only), HR sends the show-cause, the person reads and signs for the
// letter and replies under My Cases, HR gives a warning, the person appeals and it is set aside; who sees what;
// phone layout.
import { test, expect, apiAs, openMenu } from './fixtures.js'

let admin, bob, carol, bobId, caseId, caseNo
const made = []          // closed in afterAll, so the next run starts clean
const told = async () => (await (await bob.get('/api/discipline/mine/count')).json()).count

test.beforeAll(async () => {
  admin = await apiAs('admin')
  bob = await apiAs('bob')
  carol = await apiAs('carol')
  bobId = (await (await bob.get('/api/auth/me')).json()).id
})

test.afterAll(async () => {
  for (const id of made) {     // closed, penalty or appeal already: 409, left as it is
    await admin.post(`/api/discipline/cases/${id}/close`, { data: { outcome: 'withdrawn', text: 'E2E clean-up after the run' } })
  }
  for (const c of [admin, bob, carol]) await c.dispose()
})

test.describe.serial('a disciplinary case end to end', () => {
  test('a manager raises a case and sees only its stage', async ({ page, loginAs }) => {
    const before = await told()          // cases closed in the last 30 days still show under My Cases
    await loginAs('carol', '/employment-relations')
    await page.getByTestId('er-new').click()
    const form = page.getByTestId('er-new-dialog')
    await form.getByTestId('er-new-person').selectOption(String(bobId))
    await form.getByTestId('er-new-category').selectOption('misconduct')
    await form.getByTestId('er-new-place').fill('Line 2')
    await form.getByTestId('er-new-description').fill('Left the line for an hour without telling anyone')
    await form.getByTestId('er-new-save').click()
    const status = page.getByTestId('er-case-status')
    await expect(status).toContainText('Review')
    await expect(page.getByTestId('er-case-description')).toHaveCount(0)
    caseId = new URL(page.url()).searchParams.get('case')
    expect(caseId).toBeTruthy()
    made.push(caseId)
    const view = await (await carol.get(`/api/discipline/cases/${caseId}`)).json()
    caseNo = view.number
    expect(view.description).toBeUndefined()
    await page.keyboard.press('Escape')
    await expect(page.getByTestId('er-raised')).toContainText(caseNo)
    expect((await bob.get(`/api/discipline/cases/${caseId}`)).status()).toBe(404)
    expect(await told()).toBe(before)     // not shown to the person while under review
  })

  test('HR finds it in the register and sends the show-cause notice', async ({ page, loginAs }) => {
    await loginAs('admin', '/employment-relations')
    const reg = page.getByTestId('er-register')
    await expect(reg).toContainText(caseNo)
    const download = page.waitForEvent('download')
    await reg.getByTestId('er-excel').click()
    expect((await download).suggestedFilename()).toBe('disciplinary_cases.xlsx')
    await reg.getByTestId(`er-row-${caseId}`).click()
    const c = page.getByTestId('er-case')
    await expect(c.getByTestId('er-case-description')).toContainText('Left the line')
    await expect(c.getByTestId('er-case-stage')).toHaveText('Review')
    await c.getByTestId('er-action-show_cause').click()
    const act = page.getByTestId('er-act')
    await act.getByTestId('er-f-charges').fill('Left line 2 for an hour on the morning shift without leave')
    await act.getByTestId('er-act-save').click()
    await expect(act).toBeHidden()
    await expect(c.getByTestId('er-case-stage')).toHaveText('Show-Cause')
    await expect(c.getByTestId('er-event-show_cause')).toContainText('Letter')
  })

  test('the person sees My Cases, reads and signs for the letter, and replies', async ({ page, loginAs }) => {
    await loginAs('bob', '/dashboard')
    await (await openMenu(page, { space: 'me' })).getByRole('link', { name: 'My Cases' }).click()   // My Space › My Pay & Papers
    const card = page.getByTestId(`my-case-${caseId}`)
    await expect(card).toContainText(caseNo)
    await expect(card.getByTestId('my-case-stage')).toHaveText('Waiting for your reply')
    const ev = card.getByTestId('my-case-event-show_cause')
    const download = page.waitForEvent('download')
    await ev.getByRole('button', { name: 'Read the Letter' }).click()
    expect((await download).suggestedFilename()).toMatch(/\.pdf$/)
    await ev.getByRole('button', { name: 'I Have Received It' }).click()
    await expect(ev).toContainText('Received on')
    await card.getByTestId('my-case-reply').click()
    await card.getByTestId(`my-case-${caseId}-reply-text`).fill('I was called to the store by the supervisor')
    await card.getByTestId(`my-case-${caseId}-reply-send`).click()
    await expect(card.getByTestId('my-case-stage')).toHaveText('HR is deciding')
    await expect(card.getByTestId('my-case-event-reply')).toContainText('called to the store')
    expect((await (await carol.get('/api/discipline/mine/count')).json()).count).toBe(0)
  })

  test('HR gives a written warning; the appeal sets it aside', async ({ page, loginAs }) => {
    await loginAs('admin', `/employment-relations?case=${caseId}`)
    const c = page.getByTestId('er-case')
    await expect(c.getByTestId('er-event-reply')).toContainText('called to the store')
    await c.getByTestId('er-action-penalty').click()
    const act = page.getByTestId('er-act')
    await expect(act.locator('[data-testid="er-f-kind"] option[value="suspension"]')).toHaveCount(0)   // major: inquiry first
    await act.getByTestId('er-f-kind').selectOption('written_warning')
    await act.getByTestId('er-f-reason').fill('The store visit was not cleared with the line supervisor')
    await act.getByTestId('er-act-save').click()
    await expect(act).toBeHidden()
    await expect(c.getByTestId('er-case-stage')).toHaveText('Penalty')
    await expect(c.getByTestId('er-penalties')).toContainText('Written Warning')

    await loginAs('bob', '/my-cases')
    const card = page.getByTestId(`my-case-${caseId}`)
    await expect(card.getByTestId('my-case-penalty-written_warning')).toContainText('Written Warning')
    await card.getByTestId('my-case-appeal').click()
    await card.getByTestId(`my-case-${caseId}-appeal-text`).fill('The supervisor sent me to the store himself')
    await card.getByTestId(`my-case-${caseId}-appeal-send`).click()
    await expect(card.getByTestId('my-case-stage')).toHaveText('Appeal being heard')

    const r = await admin.post(`/api/discipline/cases/${caseId}/appeal-decision`,
      { data: { result: 'set_aside', text: 'The supervisor confirms he sent him' } })
    expect(r.status()).toBe(200)
    expect((await r.json()).outcome).toBe('set_aside')
    await page.reload()
    await expect(card.getByTestId('my-case-stage')).toHaveText('Penalty set aside')
  })
})

test('the register and My Cases fit a phone @mobile', async ({ page, loginAs }) => {
  const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  const one = await (await admin.post('/api/discipline/cases', { multipart: { data: JSON.stringify({
    employee_id: bobId, category: 'lateness', incident_date: new Date().toISOString().slice(0, 10), description: 'Late on five days running' }) } })).json()
  made.push(one.id)
  await admin.post(`/api/discipline/cases/${one.id}/show-cause`, { data: { charges: 'Late on five days running this week' } })
  await loginAs('admin', '/employment-relations')
  await expect(page.getByTestId(`er-card-${one.id}`)).toBeVisible()
  expect(await overflow()).toBeLessThanOrEqual(1)
  await page.getByTestId(`er-card-${one.id}`).click()
  await expect(page.getByTestId('er-actions')).toBeVisible()
  expect(await overflow()).toBeLessThanOrEqual(1)
  await loginAs('bob', '/my-cases')
  await expect(page.getByTestId(`my-case-${one.id}`)).toBeVisible()
  expect(await overflow()).toBeLessThanOrEqual(1)
})
