// My profile photo: "Take a Photo" opens the camera (the fake one here), the circle crop, saving; a file
// instead; colleagues see it in the Directory; HR takes a wrong one down; removing my own.
import { test, expect, apiAs } from './fixtures.js'

let admin, bob, bobId

test.beforeAll(async () => {
  admin = await apiAs('admin')
  bob = await apiAs('bob')
  bobId = (await (await bob.get('/api/auth/me')).json()).id
  await bob.delete('/api/profile/photo')
})

test.afterAll(async () => {
  await bob.delete('/api/profile/photo')
  for (const c of [admin, bob]) await c.dispose()
})

test('Take a Photo opens the camera, the photo is fitted in a circle and saved', async ({ page, loginAs }) => {
  await loginAs('bob', '/my-profile')
  await page.getByTestId('pf-photo-open').click()
  const dialog = page.getByTestId('pf-photo-dialog')
  await expect(dialog).toContainText('Profile Photo')
  await expect(page.getByTestId('pf-photo-remove')).toHaveCount(0)
  await page.getByTestId('pf-photo-take').click()
  await expect(page.getByTestId('pf-photo-video')).toBeVisible()
  await expect(page.getByTestId('pf-photo-capture')).toBeEnabled({ timeout: 10_000 })
  await page.getByTestId('pf-photo-capture').click()
  const crop = page.getByTestId('pf-photo-crop')
  await expect(crop.locator('img')).toBeVisible()
  await page.getByTestId('pf-photo-zoom').fill('1.5')
  await crop.focus()
  await page.keyboard.press('ArrowLeft')
  const saved = page.waitForResponse((r) => r.url().includes('/api/profile/photo') && r.request().method() === 'POST')
  await page.getByTestId('pf-photo-save').click()
  expect((await saved).status()).toBe(200)
  await expect(dialog).toHaveCount(0)
  await expect(page.getByText('Photo saved')).toBeVisible()
  await expect(page.getByTestId('pf-photo-open').locator('img')).toBeVisible()
  await expect(page.getByTestId('user-photo').first()).toBeAttached()           // the header / menu too
  const me = await (await bob.get('/api/auth/me')).json()
  expect(me.photo).toBeTruthy()
  const img = await bob.get(`/api/profile/photo/${bobId}?v=${me.photo}`)
  expect(img.status()).toBe(200)
  expect(img.headers()['content-type']).toBe('image/jpeg')
})

test('a file instead, colleagues see it, HR takes it down, I remove mine', async ({ page, loginAs }) => {
  await loginAs('bob', '/my-profile')
  await page.getByTestId('pf-photo-open').click()
  await page.getByTestId('pf-photo-file-input').setInputFiles({ name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('hello') })
  await expect(page.getByTestId('pf-photo-error')).toContainText("can't be opened as a photo")
  const png = await page.evaluate(() => {
    const c = document.createElement('canvas')
    c.width = 400; c.height = 300
    const ctx = c.getContext('2d')
    ctx.fillStyle = '#1d4ed8'; ctx.fillRect(0, 0, 400, 300)
    return c.toDataURL('image/png').split(',')[1]
  })
  await page.getByTestId('pf-photo-file-input').setInputFiles({ name: 'me.png', mimeType: 'image/png', buffer: Buffer.from(png, 'base64') })
  await expect(page.getByTestId('pf-photo-crop').locator('img')).toBeVisible()
  await page.getByTestId('pf-photo-save').click()
  await expect(page.getByTestId('pf-photo-dialog')).toHaveCount(0)

  await loginAs('admin', '/directory')
  const card = page.getByTestId(`dir-card-${bobId}`)
  await expect(card.locator('img')).toBeVisible()
  await card.getByTestId(`dir-photo-remove-${bobId}`).click()
  await expect(page.getByText(/removed\. They are told/)).toBeVisible()
  await expect(card.locator('img')).toHaveCount(0)
  expect((await (await bob.get('/api/auth/me')).json()).photo).toBeNull()

  await bob.post('/api/profile/photo', { multipart: { file: { name: 'me.png', mimeType: 'image/png', buffer: Buffer.from(png, 'base64') } } })
  await loginAs('bob', '/my-profile')
  await page.getByTestId('pf-photo-open').click()
  await page.getByTestId('pf-photo-remove').click()
  await expect(page.getByText('Photo removed')).toBeVisible()
  await expect(page.getByTestId('pf-photo-open').locator('img')).toHaveCount(0)
})

test('the server refuses what is not a photo, and only HR takes someone else\'s down', async () => {
  const bad = await bob.post('/api/profile/photo', { multipart: { file: { name: 'x.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('not a photo') } } })
  expect(bad.status()).toBe(415)
  const alice = await apiAs('alice')
  expect((await alice.delete(`/api/profile/photo/${bobId}`)).status()).toBe(403)
  await alice.dispose()
})

test('@mobile on a phone, Take a Photo opens the camera in the page (front lens, can switch)', async ({ page, loginAs }) => {
  await loginAs('bob', '/my-profile')
  await page.getByTestId('pf-photo-open').click()
  await page.getByTestId('pf-photo-take').click()
  await expect(page.getByTestId('pf-photo-video')).toBeVisible()
  await expect(page.getByTestId('pf-photo-video')).toHaveClass(/-scale-x-100/)          // the front lens, as a mirror
  await expect(page.getByTestId('pf-photo-capture')).toBeEnabled({ timeout: 10_000 })
  await page.getByTestId('pf-photo-switch').click()
  await expect(page.getByTestId('pf-photo-video')).not.toHaveClass(/-scale-x-100/)
  await expect(page.getByTestId('pf-photo-capture')).toBeEnabled({ timeout: 10_000 })
  await page.getByTestId('pf-photo-capture').click()
  await expect(page.getByTestId('pf-photo-crop').locator('img')).toBeVisible()
  const box = await page.getByTestId('pf-photo-dialog').boundingBox()
  expect(box.width).toBeLessThanOrEqual(page.viewportSize().width)
})

test('@mobile without a camera in the page, a phone opens its own camera app', async ({ page, loginAs }) => {
  await page.addInitScript(() => { if (navigator.mediaDevices) navigator.mediaDevices.getUserMedia = undefined })
  await loginAs('bob', '/my-profile')
  await page.getByTestId('pf-photo-open').click()
  const shoot = page.getByTestId('pf-photo-shoot-input')
  await expect(shoot).toHaveAttribute('capture', 'user')
  const chooser = page.waitForEvent('filechooser')
  await page.getByTestId('pf-photo-take').click()
  expect((await chooser).isMultiple()).toBe(false)
})
