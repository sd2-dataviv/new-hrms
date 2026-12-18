// 49 C1: a document's or photo's address copied from the browser's inspect window opens nothing for anyone who is
// not signed in or for another employee.
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { test, expect, apiAs } from './fixtures.js'

const PHOTO = readFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), 'assets', 'photo.jpg'))
const file = { name: 'card.jpg', mimeType: 'image/jpeg', buffer: PHOTO }
let alice, docId

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  alice = await apiAs('alice')
  const p = await alice.post('/api/profile/photo', { multipart: { file } })
  expect(p.ok(), await p.text()).toBeTruthy()
  const d = await alice.post('/api/vault/me/documents', { multipart: { kind: 'driving_licence', number: `MH12${Date.now()}`.slice(0, 15),
    expiry_date: `${new Date().getFullYear() + 2}-01-31`, file } })
  expect(d.status(), await d.text()).toBe(201)
  docId = (await d.json()).id
})

test.afterAll(async () => {
  await alice.delete('/api/profile/photo')
  await alice.dispose()
})

async function refused(page, url) {
  const r = await page.goto(url)
  expect(r.status(), url).toBe(401)
  expect(r.headers()['content-type']).toContain('json')
  expect((await r.body()).subarray(0, 3).toString('hex'), 'no picture in the answer').not.toBe('ffd8ff')
}

test('the address of a photo or document, copied from the page, opens nothing when signed out', async ({ page, loginAs, browser }) => {
  const asked = page.waitForResponse((r) => r.url().includes('/api/profile/photo/') && r.status() === 200)
  await loginAs('alice', '/my-profile')
  const seen = await asked
  expect(seen.headers()['cache-control']).toContain('no-store')
  const src = await page.getByTestId('user-photo').first().getAttribute('src')
  expect(src).toMatch(/^blob:/)                                              // what inspect shows: only this tab can open it
  expect(seen.url()).not.toMatch(/token|key=/i)

  const doc = new URL(`/api/vault/documents/${docId}/file`, page.url()).href
  const other = await browser.newContext()
  const p = await other.newPage()
  await refused(p, seen.url())
  await refused(p, doc)
  await expect(p.goto(src)).rejects.toThrow()
  // in the same browser too: the address alone carries no sign-in
  const tab = await page.context().newPage()
  await refused(tab, doc)
  await other.close()
})

test('another employee is refused', async () => {
  expect((await alice.get(`/api/vault/documents/${docId}/file`)).status()).toBe(200)
  const bob = await apiAs('bob')
  const r = await bob.get(`/api/vault/documents/${docId}/file`)
  expect(r.status()).toBe(404)
  await bob.dispose()
})
