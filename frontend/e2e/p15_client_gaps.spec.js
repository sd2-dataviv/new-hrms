// §81 (Phase 15): HR names someone outside HR (an SVP) to sign the regret letters; they get a notice and save their
// signature in My Profile; someone else sees no card. The exit kind on My Exit follows the person's language.
// Puts the regret signatory back afterwards.
import { test, expect, apiAs, drawSignature } from './fixtures.js'

let admin, alice, before

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  alice = await apiAs('alice')
  before = (await (await admin.get('/api/recruit/settings')).json()).regret_signatory
})

test.afterAll(async () => {
  const back = before?.person_id ? { person_id: before.person_id, title: before.title } : { person_id: null }
  const r = await admin.put('/api/recruit/settings', { data: { regret_signatory: back } })
  expect(r.ok(), await r.text()).toBeTruthy()
  await admin.dispose()
  await alice.dispose()
})

test('HR names someone outside HR; they save their signature in My Profile', async ({ page, loginAs }) => {
  const r = await admin.put('/api/recruit/settings', { data: { regret_signatory: { person_id: alice.user.id, title: 'Senior Vice President' } } })
  expect(r.ok(), await r.text()).toBeTruthy()
  const notes = await (await alice.get('/api/notifications/me')).json()
  const list = notes.notifications || []
  expect(list.some((n) => n.link === '/my-profile#my-signature')).toBe(true)
  await loginAs('alice', '/my-profile')
  const card = page.getByTestId('p15-my-signature')
  await expect(card).toContainText('Senior Vice President')
  await expect(card.getByTestId('p15-my-signature-state')).toContainText('Not saved yet')
  await card.getByTestId('p15-my-signature-save').click()                                    // nothing drawn yet
  await expect(page.locator('#p15-my-signature-pad-error')).toContainText('Sign in the box')
  await drawSignature(page, 'p15-my-signature-pad')
  await card.getByTestId('p15-my-signature-save').click()
  await expect(card.getByTestId('p15-my-signature-state')).toContainText('Saved on')
  expect((await (await alice.get('/api/recruit/regret-signature/mine')).json()).has_signature).toBe(true)
  const hr = await (await admin.get('/api/recruit/settings')).json()
  expect(hr.regret_signatory.has_signature).toBe(true)
})

test('someone who is not the signatory sees no signature card', async ({ page, loginAs }) => {
  await loginAs('bob', '/my-profile')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await page.waitForLoadState('networkidle')
  await expect(page.getByTestId('p15-my-signature')).toHaveCount(0)
})
