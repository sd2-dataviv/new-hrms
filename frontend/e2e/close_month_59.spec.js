// 59 A: HR closes a month from Timesheets → Close Month (the checks, who is ready, who is blocked, one sign-off).
import { test, expect } from './fixtures.js'

const json = (body, status = 200) => ({ status, contentType: 'application/json', body: JSON.stringify(body) })
const CHECKS = [
  { key: 'pending_corrections', label: 'Correction requests waiting', link: '/timesheets?tab=corrections', count: 2, people: 1 },
  { key: 'pending_leaves', label: 'Leave requests waiting', link: '/leaves', count: 0, people: 0 },
  { key: 'open_exceptions', label: 'TimeGuard exceptions open (missing check-outs, overtime, lateness)', link: '/timesheets?tab=exceptions', count: 0, people: 0 },
  { key: 'needs_check', label: 'Needs Check days (no punch while a camera was down)', link: '/attendance', count: 0, people: 0 },
]
const state = (extra) => ({ year: 2026, month: 11, ended: true, location_id: null, people: 6, signed: 1,
  ready: [{ employee_id: 990101, name: 'Close Ready One', reasons: [] }, { employee_id: 990102, name: 'Close Ready Two', reasons: [] }],
  blocked: [{ employee_id: 990103, name: 'Close Blocked', reasons: ['Correction requests waiting'] }], blocked_total: 3,
  checks: CHECKS, payroll: { draft: 2, final: 0, none: 4 }, ...extra })

async function mockClose(page, body, post) {
  await page.route((url) => new URL(url).pathname === '/api/timesheets/close', (route) => {
    if (route.request().method() === 'GET') return route.fulfill(json(body))
    post.push(route.request().postDataJSON())
    return route.fulfill(json({ signed: 2, already_signed: 0, skipped: [], left: 3 }))
  })
}

test('close month: checks, ready and blocked lists, and one sign-off for everyone ready', async ({ page, loginAs }) => {
  const posts = []
  await mockClose(page, state(), posts)
  await loginAs('admin', '/timesheets?tab=close')
  const box = page.getByTestId('close-month')
  await expect(box).toBeVisible()
  await expect(page.getByTestId('close-status')).toHaveText('1 of 6 signed off')
  const corr = page.getByTestId('close-check-pending_corrections')
  await expect(corr.getByRole('link')).toHaveAttribute('href', '/timesheets?tab=corrections')
  await expect(page.getByTestId('close-check-pending_leaves').getByRole('link')).toHaveCount(0)
  await expect(page.getByTestId('close-pay-none')).toContainText('4')
  await expect(page.getByTestId('close-ready')).toContainText('Close Ready Two')
  await expect(page.getByTestId('close-blocked-990103')).toContainText('Correction requests waiting')
  await expect(page.getByTestId('close-blocked')).toContainText('and 2 more')
  await page.getByTestId('close-sign').click()
  await expect(page.getByTestId('close-confirm')).toContainText('Sign Off 2 Timesheets?')
  await page.getByTestId('close-confirm-ok').click()
  await expect(page.getByText('Signed off 2 timesheets. 3 still blocked.')).toBeVisible()
  expect(posts).toEqual([{ year: 2026, month: 11, location_id: null }])
  await corr.getByRole('link').click()
  await expect(page).toHaveURL(/\/timesheets\?tab=corrections$/)
  await expect(page.getByRole('tab', { name: 'Corrections' })).toHaveAttribute('aria-selected', 'true')
})

test('close month: a month that has not ended cannot be closed', async ({ page, loginAs }) => {
  await mockClose(page, state({ ended: false }), [])
  await loginAs('admin', '/timesheets')
  await page.getByTestId('ts-tab-close').click()
  await expect(page).toHaveURL(/tab=close/)
  await expect(page.getByTestId('close-sign')).toBeDisabled()
  await expect(page.locator('#close-not-ended')).toHaveText('A month can be closed after it ends.')
})

test('close month fits a phone without sideways scroll @mobile', async ({ page, loginAs }) => {
  await mockClose(page, state(), [])
  await loginAs('admin', '/timesheets?tab=close')
  await expect(page.getByTestId('close-sign')).toBeVisible()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  expect(wide).toBe(false)
})
