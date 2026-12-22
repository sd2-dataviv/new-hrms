// QA sweep (performance, 1:1s, learning, HR policies): Title Case on the PIP forms, a 1:1 can't be moved into the
// past and a finished 1:1 keeps its points, a learning link that isn't a web address is never a link, and deleting
// a policy people accepted keeps it switched off.
import { test, expect, apiAs } from './fixtures.js'

const sfx = () => Date.now().toString(36).slice(-5) + Math.random().toString(36).slice(2, 4)
const day = (n) => {
  const d = new Date(Date.now() + n * 864e5)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
// Requests of a method to a path, as they leave the browser
function watch(page, method, path) {
  const seen = []
  page.on('request', (r) => {
    if (r.method() === method && new URL(r.url()).pathname.match(path)) seen.push(r.url())
  })
  return seen
}
// window.confirm: answered as `ask.answer` says, every question kept
function confirms(page) {
  const ask = { answer: 'dismiss', seen: [] }
  page.on('dialog', async (d) => {
    ask.seen.push(d.message())
    if (ask.answer === 'accept') await d.accept(); else await d.dismiss()
  })
  return ask
}
const json = (body, status = 200) => ({ status, contentType: 'application/json', body: JSON.stringify(body) })

const PIP = {
  id: 9901, role: 'manager', status: 'active', length_days: 60, start_date: day(-10), end_date: day(50),
  reason: 'Rejects twice the line average', goals: [{ text: 'Rejects under 2% for 4 weeks' }], support: 'Buddy on the line',
  employee: { id: 9902, name: 'Ravi Kumar' }, manager: { id: 9903, name: 'Carol' }, checkins: [],
  can: { checkin: true, outcome: true }, exit_offer: null,
}

test('PIP: the check-in and outcome forms use Title Case labels', async ({ page, loginAs }) => {
  await page.route((url) => new URL(url).pathname === `/api/performance/pips/${PIP.id}`, (r) => r.fulfill(json(PIP)))
  await loginAs('carol', `/performance/pips/${PIP.id}`)
  await expect(page.getByTestId('pip-page')).toBeVisible()
  await expect(page.locator('label[for="ci-note"]')).toHaveText('What You Talked About')
  await expect(page.getByTestId('ci-form')).toContainText('How It Is Going')
  await expect(page.getByTestId('ci-form')).toContainText('On Track')
  await expect(page.locator('label[for="oc-note"]')).toHaveText('How It Went')
  await page.getByTestId('oc-form').getByText('Extended', { exact: true }).click()
  await expect(page.locator('label[for="oc-days"]')).toHaveText('How Many More Days')
  await expect(page.getByTestId('oc-form')).toContainText('Not Successful')
})

test('1:1: a past day is refused before sending; a finished 1:1 keeps its points', async ({ page, loginAs }) => {
  const carol = await apiAs('carol')
  const alice = await apiAs('alice')
  const made = await carol.post('/api/one-on-ones', { data: { report_id: alice.user.id, scheduled_at: `${day(3)}T10:00:00` } })
  test.skip(!made.ok(), 'Alice does not report to Carol in this data')
  const o = await made.json()
  const text = `Safety shoes ${sfx()}`
  const view = await (await carol.post(`/api/one-on-ones/${o.id}/items`, { data: { kind: 'agenda', text } })).json()
  const item = view.items.find((i) => i.text === text)            // the route answers with the whole 1:1
  await loginAs('carol', `/one-on-ones/${o.id}`)
  await page.getByTestId('o3-move').click()
  await expect(page.locator('#o3-move-date')).toHaveAttribute('min', day(0))
  const puts = watch(page, 'PUT', new RegExp(`/api/one-on-ones/${o.id}$`))
  await page.locator('#o3-move-date').fill(day(-2))
  await page.getByTestId('o3-move-form').getByRole('button', { name: 'Save' }).click()
  await expect(page.locator('#o3-move-date-error')).toContainText('Pick today or a day ahead')
  expect(puts).toHaveLength(0)
  await page.getByTestId('o3-move-form').getByRole('button', { name: 'Back' }).click()

  const deletes = watch(page, 'DELETE', /\/api\/one-on-ones\/items\//)
  await page.getByTestId(`o3-remove-${item.id}`).click()
  await expect(page.getByTestId('confirm-dialog')).toContainText('Remove')
  await page.getByTestId('confirm-dialog-cancel').click()
  await expect(page.getByTestId('confirm-dialog')).toBeHidden()
  expect(deletes).toHaveLength(0)                                   // cancelled: nothing removed
  await carol.post(`/api/one-on-ones/${o.id}/complete`)
  await page.reload()
  await expect(page.getByTestId(`o3-item-${item.id}`)).toBeVisible()
  await expect(page.getByTestId(`o3-remove-${item.id}`)).toHaveCount(0)
})

test('learning: a link that is not a web address is shown as text, never as a link', async ({ page, loginAs }) => {
  const course = {
    id: 9911, title: 'Safety basics', status: 'assigned', state: 'assigned', category: null, languages: ['en'],
    has_quiz: false, seen: [], items: [{ id: 1, kind: 'link', title: 'Bad link', url: 'javascript:alert(1)' }],
  }
  await page.route((url) => new URL(url).pathname === `/api/learning/assignments/${course.id}`, (r) => r.fulfill(json(course)))
  await loginAs('alice', `/learning/${course.id}`)
  await expect(page.getByTestId('learning-player')).toContainText('Bad link')
  await expect(page.locator('a[href^="javascript:"]')).toHaveCount(0)
})

test('HR policies: deleting a policy people accepted says it was switched off and kept', async ({ page, loginAs }) => {
  const admin = await apiAs('admin')
  const name = `Phones on the floor ${sfx()}`
  const made = await admin.post('/api/hr-policies', { data: { policy_name: name, category: 'conduct', description: 'Lockers only.' } })
  expect(made.ok()).toBeTruthy()
  const p = await made.json()
  await page.route((url) => new URL(url).pathname === `/api/hr-policies/${p.id}`, (r) => (r.request().method() === 'DELETE'
    ? r.fulfill(json({ archived: true, acceptances: 2 })) : r.continue()))
  await loginAs('admin', '/hr-policies')
  await page.getByRole('button', { name: `Delete ${name}` }).click()
  await expect(page.getByTestId('confirm-dialog')).toContainText('switched off and kept')
  await page.getByTestId('confirm-dialog-ok').click()
  await expect(page.getByText('Switched off and kept: 2 acceptances on record')).toBeVisible()
  await admin.delete(`/api/hr-policies/${p.id}`)
})
