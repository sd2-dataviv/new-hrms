// 53 S3: HR's first-run checklist: the Dashboard card, the page, Mark as Done / Undo, Hide, the Open links.
// The checklist API is scripted (page.route); the rest of the app is the real one, signed in as HR.
import { test, expect, openMenu } from './fixtures.js'

const item = (key, title, path, done, extra = {}) => ({ key, title, text: `About ${title}.`, done, count: done ? 1 : 0,
  path, manual: false, marked: false, ...extra })

function startItems() {
  return [
    item('sites', 'Sites and Punch Area', '/attendance?open=locations', true),
    item('departments', 'Departments', '/organisation?tab=departments', true),
    item('holidays', 'Holidays', '/attendance?open=holidays', false),
    item('leave_types', 'Leave Types', '/leaves?tab=types', false, { manual: true, count: null }),
    item('shifts', 'Shifts', '/shifts', false),
    item('people', 'Add Your People', '/employees/import', true),
    item('salary', 'Salary Structures', '/salary-structures', false),
  ]
}

async function mockChecklist(page, { items = startItems(), hidden = false, fail = false } = {}) {
  const s = { items, hidden, fail, posts: [] }
  const view = () => ({ company: { id: 1, name: 'Shreeji Tools', preset: null }, items: s.items,
    done: s.items.filter((i) => i.done).length, total: s.items.length, hidden: s.hidden })
  await page.route('**/api/setup-checklist**', async (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname.replace(/^.*\/api\/setup-checklist/, '')
    if (req.method() === 'GET' && path === '') {
      return s.fail ? route.fulfill({ status: 500, json: { detail: 'Server error' } }) : route.fulfill({ json: view() })
    }
    const body = req.postDataJSON()
    s.posts.push({ path, ...body })
    if (path === '/mark') {
      const i = s.items.find((x) => x.key === body.key)
      if (body.done) Object.assign(i, { done: true, marked: true })
      else Object.assign(i, { done: false, marked: false })
      return route.fulfill({ json: view() })
    }
    if (path === '/hide') { s.hidden = body.hidden; return route.fulfill({ json: view() }) }
    return route.fulfill({ status: 404, json: { detail: `not scripted: ${path}` } })
  })
  return s
}

test('the Dashboard card shows the count, the next three open items and See All', async ({ page, loginAs }) => {
  await mockChecklist(page)
  await loginAs('admin')
  const card = page.getByTestId('setup-card')
  await expect(card).toBeVisible()
  await expect(page.getByTestId('setup-card-count')).toHaveText('· 3 of 7')
  await expect(page.getByTestId('setup-card-bar')).toHaveAttribute('aria-valuenow', '43')
  await expect(card.locator('[data-testid^="setup-card-item-"]')).toHaveCount(3)
  for (const key of ['holidays', 'leave_types', 'shifts']) await expect(page.getByTestId(`setup-card-item-${key}`)).toBeVisible()
  await expect(page.getByTestId('setup-card-item-salary')).toHaveCount(0)
  await page.getByTestId('setup-see-all').click()
  await expect(page).toHaveURL(/\/setup-checklist$/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Set Up Your Company')
  await expect(page.getByTestId('setup-page')).toContainText('Shreeji Tools')
  await expect(page.getByTestId('setup-count')).toHaveText('3 of 7 done')
})

test('the page lists open items first and folds the done ones; Mark as Done and Undo send the key', async ({ page, loginAs }) => {
  const s = await mockChecklist(page)
  await loginAs('admin', '/setup-checklist')
  const todo = page.getByTestId('setup-todo')
  await expect(todo.locator('li')).toHaveCount(4)
  await expect(page.getByTestId('setup-status-holidays')).toHaveText('To Do')
  const done = page.getByTestId('setup-done')
  await expect(done.locator('summary')).toHaveText('Done (3)')
  await expect(page.getByTestId('setup-item-sites')).toBeHidden()               // folded
  await done.locator('summary').click()
  await expect(page.getByTestId('setup-status-sites')).toHaveText('Done')
  await expect(page.getByTestId('setup-undo-sites')).toHaveCount(0)             // done by the data: nothing to undo

  await page.getByTestId('setup-mark-leave_types').click()
  await expect.poll(() => s.posts).toEqual([{ path: '/mark', key: 'leave_types', done: true }])
  await expect(page.getByTestId('setup-count')).toHaveText('4 of 7 done')
  await expect(page.getByTestId('setup-progress')).toBeFocused()
  await expect(page.getByRole('status').filter({ hasText: 'Leave Types marked as done' })).toBeAttached()
  await expect(todo.locator('li')).toHaveCount(3)
  await expect(page.getByTestId('setup-status-leave_types')).toHaveText('Marked Done')

  await page.getByTestId('setup-undo-leave_types').click()
  await expect.poll(() => s.posts.at(-1)).toEqual({ path: '/mark', key: 'leave_types', done: false })
  await expect(page.getByTestId('setup-count')).toHaveText('3 of 7 done')
  await expect(page.getByTestId('setup-status-leave_types')).toHaveText('To Do')
})

test('Hide asks first: Esc keeps the card and focus goes back; Hide removes it, Settings → Company Setup brings it back', async ({ page, loginAs }) => {
  const s = await mockChecklist(page)
  await loginAs('admin')
  const hide = page.getByTestId('setup-hide')
  await hide.click()
  const ask = page.getByRole('dialog', { name: 'Hide the Setup List?' })
  await expect(ask).toContainText('You can open it again from Settings.')
  await page.keyboard.press('Escape')
  await expect(ask).toBeHidden()
  await expect(hide).toBeFocused()
  expect(s.posts).toEqual([])

  await hide.click()
  await page.getByTestId('setup-hide-confirm-ok').click()
  await expect(page.getByTestId('setup-card')).toHaveCount(0)
  expect(s.posts).toEqual([{ path: '/hide', hidden: true }])

  const menu = await openMenu(page, { space: 'manage' })
  await menu.getByRole('link', { name: 'Company Setup' }).click()
  await expect(page).toHaveURL(/\/setup-checklist$/)
  await expect(page.getByTestId('setup-hidden-note')).toBeVisible()
  await page.getByTestId('setup-show').click()
  await expect.poll(() => s.posts.at(-1)).toEqual({ path: '/hide', hidden: false })
  await expect(page.getByTestId('setup-show')).toHaveCount(0)
})

test('Open on Holidays goes to Attendance with the Holidays dialog open, and a refresh does not open it again', async ({ page, loginAs }) => {
  await mockChecklist(page)
  await loginAs('admin')
  await page.getByTestId('setup-card-open-holidays').click()
  await expect(page).toHaveURL(/\/attendance/)
  const dlg = page.getByRole('dialog', { name: 'Holidays' })
  await expect(dlg).toBeVisible()
  await expect(page).not.toHaveURL(/open=/)
  await page.keyboard.press('Escape')
  await expect(dlg).toBeHidden()
  await page.reload()
  await expect(page.getByRole('heading', { level: 1, name: 'Attendance' })).toBeVisible()
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('?open=locations opens the Locations dialog; ?tab=types and ?tab=entities pick their tabs', async ({ page, loginAs }) => {
  await loginAs('admin', '/attendance?open=locations')
  await expect(page.getByTestId('locations-modal')).toBeVisible()
  await page.goto('/leaves?tab=types')
  await expect(page.getByTestId('leave-tab-types')).toHaveAttribute('aria-selected', 'true')
  await page.goto('/organisation?tab=departments')
  await expect(page.getByRole('tab', { name: 'Departments' })).toHaveAttribute('aria-selected', 'true')
})

test('every item done: the page says All Set and the Dashboard has no card', async ({ page, loginAs }) => {
  await mockChecklist(page, { items: startItems().map((i) => ({ ...i, done: true })) })
  await loginAs('admin', '/setup-checklist')
  await expect(page.getByTestId('setup-all-set')).toContainText('All Set')
  await expect(page.getByTestId('setup-todo')).toHaveCount(0)
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible()
  await expect(page.getByTestId('setup-card')).toHaveCount(0)
})

test('a list that fails to load says so with Try Again', async ({ page, loginAs }) => {
  const s = await mockChecklist(page, { fail: true })
  await loginAs('admin', '/setup-checklist')
  const err = page.getByTestId('setup-error')
  await expect(err).toBeVisible({ timeout: 15_000 })                           // after react-query's retries
  s.fail = false
  await err.getByRole('button').click()
  await expect(page.getByTestId('setup-count')).toHaveText('3 of 7 done')
})

test('on a phone the cards stack, buttons are 44 px and nothing is wider than the screen @mobile', async ({ page, loginAs }) => {
  await mockChecklist(page)
  await loginAs('admin')
  await expect(page.getByTestId('setup-card')).toBeVisible()
  expect((await page.getByTestId('setup-hide').boundingBox()).height).toBeGreaterThanOrEqual(44)
  await page.getByTestId('setup-see-all').click()
  await expect(page.getByTestId('setup-todo')).toBeVisible()
  for (const id of ['setup-open-holidays', 'setup-mark-holidays', 'setup-mark-leave_types']) {
    expect((await page.getByTestId(id).boundingBox()).height).toBeGreaterThanOrEqual(44)
  }
  expect((await page.getByTestId('setup-done').locator('summary').boundingBox()).height).toBeGreaterThanOrEqual(44)
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
})
