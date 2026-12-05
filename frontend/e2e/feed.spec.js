// Phase 16 B smoke: the Feed and Awards pages open without errors; HR posts a pinned announcement for one test
// site through the composer and sees the read count; a worker of that site on a 390px phone sees it, reacts and
// comments; a worker of another site doesn't see it; a reported comment is hidden by HR; a manager's nomination
// becomes the winner's post in the feed.
import { test, expect, apiAs, apiLogin } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const PW = 'Welcome@123'
let admin, siteA, siteB, mgr, workerA, workerB, apiMgr, apiA, apiB, postId, commentId

test.describe.configure({ mode: 'serial' })

const person = (key) => ({ email: `feed.${key}.${TAG}@company.com`, password: PW })

async function makePerson(key, name, data) {
  const r = await admin.post('/api/employees', { data: { name, ...person(key), designation: 'Fitter', ...data } })
  expect(r.ok(), await r.text()).toBeTruthy()
  return r.json()
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  siteA = await (await admin.post('/api/locations', { data: { name: `QA Feed A ${TAG}`, timezone: 'Asia/Kolkata' } })).json()
  siteB = await (await admin.post('/api/locations', { data: { name: `QA Feed B ${TAG}`, timezone: 'Asia/Dubai' } })).json()
  expect(siteA.id && siteB.id).toBeTruthy()
  mgr = await makePerson('mgr', `Feed Manager ${TAG}`, { role: 'manager', location_id: siteA.id })
  workerA = await makePerson('a', `Feed Worker A ${TAG}`, { role: 'employee', location_id: siteA.id, reporting_manager_id: mgr.id })
  workerB = await makePerson('b', `Feed Worker B ${TAG}`, { role: 'employee', location_id: siteB.id })
  apiMgr = await apiAs(person('mgr'))
  apiA = await apiAs(person('a'))
  apiB = await apiAs(person('b'))
})

test.afterAll(async () => {
  for (const e of [workerA, workerB, mgr]) if (e?.id) await admin.put(`/api/employees/${e.id}`, { data: { is_active: false } })
  for (const s of [siteA, siteB]) if (s?.id) await admin.put(`/api/locations/${s.id}`, { data: { is_active: false } })
  for (const c of [apiMgr, apiA, apiB, admin]) await c?.dispose()
})

test('the pages open without errors', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/feed')
  await expect(page.getByTestId('feed-page')).toBeVisible()
  await expect(page.getByTestId('feed-compose')).toBeVisible()
  await page.goto('/awards')
  await expect(page.getByTestId('awards-page')).toBeVisible()
  await page.goto('/reports')
  await page.getByRole('tab', { name: 'Broadcast' }).click()
  await expect(page.getByTestId('broadcast-to-feed')).toBeVisible()        // the feed composer, and the plain form still there
  await expect(page.getByTestId('broadcast-form')).toBeVisible()
  expect(errors).toEqual([])
})

test('HR posts a pinned announcement for one site and sees the read count', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/feed?compose=1')
  await expect(page.getByTestId('feed-composer')).toBeVisible()
  await page.getByTestId('feed-post').click()                               // empty: the message is asked for
  await expect(page.locator('#feed-text-error')).toBeVisible()
  await expect(page.locator('#feed-text')).toBeFocused()
  await page.getByTestId('feed-title').fill(`Safety week ${TAG}`)
  await page.getByTestId('feed-text').fill(`Helmets on at all times ${TAG}`)
  await page.getByTestId('feed-who-choose').check({ force: true })
  await page.getByTestId(`feed-aud-location_ids-${siteA.id}`).check()
  await page.getByTestId('feed-pinned').check()
  await page.getByTestId('feed-post').click()
  await expect(page.getByTestId('feed-composer')).toHaveCount(0)
  const list = await (await admin.get('/api/feed', { params: { kind: 'announcement', limit: 50 } })).json()
  const mine = list.items.find((i) => i.text === `Helmets on at all times ${TAG}`)
  expect(mine?.pinned).toBe(true)
  postId = mine.id
  await expect(page.getByTestId(`feed-pinned-post-${postId}`)).toBeVisible()
  await expect(page.getByTestId(`feed-reads-${postId}`)).toHaveText('0 of 2 have read it')   // the manager and worker A
  expect(errors).toEqual([])
})

test('on a phone: the worker of that site sees it, reacts and comments', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const { token, user } = await apiLogin(person('a'))
  await page.addInitScript(([t, u]) => { localStorage.setItem('token', t); localStorage.setItem('user', JSON.stringify(u)) }, [token, user])
  await page.goto('/feed')
  const card = page.getByTestId(`feed-item-post-${postId}`)
  await expect(card).toBeVisible()
  await expect(page.getByTestId(`feed-pinned-post-${postId}`)).toBeVisible()
  await page.getByTestId(`feed-react-${postId}-like`).click()
  await expect(page.getByTestId(`feed-react-count-${postId}-like`)).toHaveText('1')
  await page.getByTestId(`feed-comment-input-${postId}`).fill(`Noted, thanks ${TAG}`)
  await page.getByTestId(`feed-comment-send-${postId}`).click()
  await expect(card.getByText(`Noted, thanks ${TAG}`)).toBeVisible()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  expect(wide).toBe(false)
  expect(errors).toEqual([])
  await ctx.close()
  const post = await (await apiA.get(`/api/feed/posts/${postId}`)).json()
  commentId = post.comments.find((c) => c.text === `Noted, thanks ${TAG}`).id
  const reads = await (await admin.get(`/api/feed/posts/${postId}/reads`)).json()
  expect(reads.read).toBeGreaterThanOrEqual(1)
})

test('a worker of another site does not see it', async ({ page, loginAs }) => {
  const feed = await (await apiB.get('/api/feed', { params: { limit: 50 } })).json()
  expect(feed.items.some((i) => i.id === postId && i.source === 'post')).toBe(false)
  expect((await apiB.get(`/api/feed/posts/${postId}`)).status()).toBe(404)
  await loginAs(person('b'), '/feed')
  await expect(page.getByTestId('feed-page')).toBeVisible()
  await expect(page.getByTestId(`feed-item-post-${postId}`)).toHaveCount(0)
})

test('a reported comment is hidden by HR', async ({ page, loginAs }) => {
  const r = await apiMgr.post(`/api/feed/comments/${commentId}/report`, { data: { reason: 'Test report' } })
  expect(r.ok(), await r.text()).toBeTruthy()
  const inbox = await (await admin.get('/api/inbox')).json()
  expect(inbox.items.some((i) => i.kind === 'feed_report' && i.id === commentId)).toBe(true)
  await loginAs('admin', `/feed?post=${postId}`)
  await expect(page.getByTestId(`feed-comment-reported-${commentId}`)).toBeVisible()
  await expect(page.getByTestId(`feed-reads-${postId}`)).toHaveText(/[12] of 2 ha(s|ve) read it$/)
  await page.getByTestId(`feed-comment-hide-${commentId}`).click()
  await expect(page.getByTestId(`feed-comment-unhide-${commentId}`)).toBeVisible()
  const post = await (await apiA.get(`/api/feed/posts/${postId}`)).json()
  expect(post.comments.some((c) => c.id === commentId)).toBe(false)
})

test('a nomination becomes the winner post', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/awards')
  await page.getByTestId('aw-add').click()
  await page.getByTestId('aw-new-name').fill(`Employee of the month ${TAG}`)
  await page.getByTestId('aw-new-site').selectOption(String(siteA.id))
  await page.getByTestId('aw-new-save').click()
  await expect(page.getByTestId('aw-new')).toHaveCount(0)
  const award = (await (await admin.get('/api/awards')).json()).find((a) => a.name === `Employee of the month ${TAG}`)
  expect(award?.status).toBe('open')
  expect((await apiB.post(`/api/awards/${award.id}/nominations`, { data: { nominee_id: workerA.id, reason: 'Not my report at all' } })).status()).toBe(403)
  const n = await apiMgr.post(`/api/awards/${award.id}/nominations`, { data: { nominee_id: workerA.id, reason: `Kept line 3 running all night ${TAG}` } })
  expect(n.status(), await n.text()).toBe(201)
  const nom = (await n.json()).nominations[0]
  await page.reload()
  await page.getByTestId(`aw-pick-${nom.id}`).click()
  await page.getByTestId(`aw-confirm-${nom.id}`).click()
  await expect(page.getByTestId(`aw-winner-${award.id}`)).toContainText(`Feed Worker A ${TAG}`)
  const feed = await (await apiA.get('/api/feed', { params: { kind: 'award' } })).json()
  expect(feed.items.some((i) => i.kind === 'award' && i.subject?.id === workerA.id && i.ref?.award_id === award.id)).toBe(true)
  const other = await (await apiB.get('/api/feed', { params: { kind: 'award' } })).json()
  expect(other.items.some((i) => i.ref?.award_id === award.id)).toBe(false)     // the site's feed only
  expect(errors).toEqual([])
})
