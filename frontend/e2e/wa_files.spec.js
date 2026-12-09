// Roadmap 32: HR sends a file as Alice in the WhatsApp test chat: it goes to her documents (kind "Other", which a
// later run replaces), and a second file is cancelled. Nothing leaves the server.
import { test, expect, apiAs } from './fixtures.js'

let admin, alice, aliceId, features
const PDF = Buffer.from('%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n')

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  alice = await apiAs('alice')
  aliceId = alice.user.id
  features = (await (await admin.get('/api/messaging/self-service')).json()).features
  await admin.put('/api/messaging/self-service', { data: { features: { files: true } } })
})

test.afterAll(async () => {
  if (features) await admin.put('/api/messaging/self-service', { data: { features } })
  await admin.dispose()
  await alice.dispose()
})

test('a file in the test chat is asked about but never saved for the employee; another is cancelled', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/messaging')
  await page.getByTestId('msg-tab-selfservice').click()
  await expect(page.getByTestId('wa-settings')).toBeVisible()
  await expect(page.getByTestId('wa-feature-files')).toBeChecked()
  await page.getByTestId('wa-test-employee').selectOption(String(aliceId))
  const log = page.getByTestId('wa-chat-log')
  const opt = (name) => log.getByRole('button', { name, exact: true }).last()
  const wait = (path) => page.waitForResponse((x) => x.url().endsWith(path) && x.request().method() === 'POST')
  const name = `e2e-${Date.now()}.pdf`

  await page.getByTestId('wa-test-text').fill('my certificate')
  let [r] = await Promise.all([wait('/self-service/test-file'),
    page.getByTestId('wa-test-attach').setInputFiles({ name, mimeType: 'application/pdf', buffer: PDF })])
  expect(r.ok(), await r.text()).toBeTruthy()
  await expect(log.getByTestId('wa-bubble-me').last()).toContainText(name)
  await expect(log.getByTestId('wa-bubble-bot').last()).toContainText('Got your document. What is it for?')
  await expect(page.getByTestId('wa-test-text')).toHaveValue('')

  ;[r] = await Promise.all([wait('/self-service/test'), opt('My ID / document').click()])
  await expect(log.getByTestId('wa-bubble-bot').last()).toContainText('Which document is it?')
  ;[r] = await Promise.all([wait('/self-service/test'), opt('Other').click()])
  await expect(log.getByTestId('wa-bubble-bot').last()).toContainText('Its number')
  ;[r] = await Promise.all([wait('/self-service/test'), opt('Skip').click()])
  // HR's test chat never acts as the employee (2026-12-08 sweep)
  await expect(log.getByTestId('wa-bubble-bot').last()).toContainText('The test chat shows replies only')

  const mine = await (await alice.get('/api/vault/me')).json()
  const docs = JSON.stringify(mine)
  expect(docs).not.toContain(name.replace('.pdf', ''))

  ;[r] = await Promise.all([wait('/self-service/test-file'),
    page.getByTestId('wa-test-attach').setInputFiles({ name: 'photo.png', mimeType: 'image/png', buffer: Buffer.from('not an image') })])
  await expect(log.getByTestId('wa-bubble-bot').last()).toContainText('Please send a photo (JPG, PNG) or a PDF')

  ;[r] = await Promise.all([wait('/self-service/test-file'),
    page.getByTestId('wa-test-attach').setInputFiles({ name: 'second.pdf', mimeType: 'application/pdf', buffer: PDF })])
  ;[r] = await Promise.all([wait('/self-service/test'), opt('Cancel').click()])
  await expect(log.getByTestId('wa-bubble-bot').last()).toContainText('the file was not kept')
  expect(errors).toEqual([])
})
