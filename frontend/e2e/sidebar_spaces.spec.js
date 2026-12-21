// Sidebar plan A (2026-12-19): one menu in two spaces. My Space (your own things) and Manage (team and company
// work); a switch only for people with team or HR pages. Home on top without a heading, other groups fold, the
// open page's group opens by itself, the person's own settings are in the menu under their name; Ctrl K finds all.
import { test, expect, openMenu, openProfileMenu, sidebar } from './fixtures.js'

const groupsOf = (menu) => menu.locator('[data-testid^="nav-group-"]').evaluateAll((bs) => bs.map((b) => b.dataset.testid))

test('an employee has one space: Home on top, the My Space groups, Leaving the Company under their name', async ({ page, loginAs }) => {
  await loginAs('alice', '/dashboard')
  const menu = await openMenu(page)
  await expect(menu.getByTestId('nav-space')).toHaveCount(0)
  expect(await groupsOf(menu)).toEqual(['nav-group-Work', 'nav-group-PayPapers', 'nav-group-Grow', 'nav-group-Company'])
  const order = await menu.locator('nav').evaluate((nav) => [...nav.querySelectorAll('a, [data-testid^="nav-group-"]')]
    .map((n) => n.getAttribute('href') || n.dataset.testid))
  expect(order.slice(0, 2)).toEqual(['/inbox', '/dashboard'])
  expect(order.indexOf('/feed')).toBeLessThan(order.indexOf('nav-group-Work'))
  await expect(menu.locator('a[href="/dashboard"]')).toHaveAttribute('aria-current', 'page')
  await expect(menu.getByRole('link', { name: 'Punch', exact: true })).toBeVisible()
  await expect(menu.locator('a[href="/my-documents"]')).toBeVisible()
  for (const gone of ['/documents', '/my-exit', '/employees', '/workflow', '/access-review']) {
    await expect(menu.locator(`nav a[href="${gone}"]`), gone).toHaveCount(0)
  }

  const name = menu.getByTestId('profile-menu-button')
  await expect(name).toHaveAttribute('aria-haspopup', 'menu')
  const pm = await openProfileMenu(page)
  await expect(name).toHaveAttribute('aria-expanded', 'true')
  await expect(pm.getByRole('menuitem', { name: 'My Profile' })).toBeFocused()
  await page.keyboard.press('ArrowDown')
  await expect(pm.getByRole('menuitem', { name: 'Sign-in Security' })).toBeFocused()
  await expect(pm.getByTestId('sidebar-leaving-link')).toHaveText('Leaving the Company')
  await expect(pm.getByTestId('sidebar-leaving-link')).toHaveAttribute('href', '/my-exit')
  await expect(pm.getByRole('menuitem', { name: 'Change password' })).toBeVisible()
  await expect(pm.getByRole('menuitem', { name: 'Sign out' })).toBeVisible()
  await expect(pm.getByRole('menuitem', { name: 'Stand-in While Away' })).toHaveCount(0)   // not an approver
  await page.keyboard.press('Escape')
  await expect(pm).toHaveCount(0)
  await expect(name).toBeFocused()
  await expect(name).toHaveAttribute('aria-expanded', 'false')
  await expect(menu.getByRole('button', { name: 'Sign out' })).toBeVisible()      // still one click away

  await openProfileMenu(page)
  await page.getByTestId('sidebar-leaving-link').click()
  await expect(page).toHaveURL(/\/my-exit$/)
  await expect(page.getByTestId('profile-menu')).toHaveCount(0)
})

test('HR starts in Manage with Settings; My Space has Punch under My Work; the pick is kept after a reload', async ({ page, loginAs }) => {
  await loginAs('admin', '/dashboard')
  const menu = sidebar(page)
  const me = menu.getByTestId('nav-space-me')
  const manage = menu.getByTestId('nav-space-manage')
  await expect(manage).toHaveAttribute('aria-pressed', 'true')
  await expect(me).toHaveAttribute('aria-pressed', 'false')
  await expect(menu.getByRole('link', { name: 'AI Assistant', exact: true })).toBeVisible()   // Manage's Home
  expect(await groupsOf(menu)).toEqual(expect.arrayContaining(['nav-group-People', 'nav-group-Time', 'nav-group-Settings']))

  const settings = menu.getByTestId('nav-group-Settings')            // a closed group: no links in the page
  await expect(settings).toHaveAttribute('aria-expanded', 'false')
  await expect(menu.getByRole('link', { name: 'Organisation', exact: true })).toHaveCount(0)
  await settings.click()
  await expect(settings).toHaveAttribute('aria-expanded', 'true')
  await expect(menu.getByRole('link', { name: 'Organisation', exact: true })).toBeVisible()
  await expect(menu.getByRole('link', { name: 'Roles and Access', exact: true })).toBeVisible()
  await expect(settings.locator('xpath=..').locator('a[href="/access-review"]')).toHaveCount(0)   // under People now
  await expect(menu.getByRole('link', { name: 'Punch', exact: true })).toHaveCount(0)

  await me.click()
  await expect(me).toHaveAttribute('aria-pressed', 'true')
  await expect(menu.getByTestId('nav-group-Settings')).toHaveCount(0)
  const work = menu.getByTestId('nav-group-Work')
  await expect(work).toHaveAttribute('aria-expanded', 'false')
  await work.click()
  await expect(menu.getByRole('link', { name: 'Punch', exact: true })).toBeVisible()

  await page.reload()
  await expect(me).toHaveAttribute('aria-pressed', 'true')
  await expect(work).toHaveAttribute('aria-expanded', 'true')
  await expect(menu.getByRole('link', { name: 'Punch', exact: true })).toBeVisible()
  await manage.click()
  await expect(menu.getByTestId('nav-group-Settings')).toHaveAttribute('aria-expanded', 'true')   // each space keeps its own
})

test('HR on a My Space page sees My Space by itself; a pick on that page wins until the next page', async ({ page, loginAs }) => {
  await loginAs('admin', '/dashboard')
  const menu = sidebar(page)
  await expect(menu.getByTestId('nav-space-manage')).toHaveAttribute('aria-pressed', 'true')
  await page.goto('/punch')
  await expect(menu.getByTestId('nav-space-me')).toHaveAttribute('aria-pressed', 'true')
  await expect(menu.getByTestId('nav-group-Work')).toHaveAttribute('aria-expanded', 'true')
  await expect(menu.locator('a[href="/punch"]')).toHaveAttribute('aria-current', 'page')

  await menu.getByTestId('nav-space-manage').click()
  await expect(menu.getByTestId('nav-space-manage')).toHaveAttribute('aria-pressed', 'true')
  await expect(menu.getByTestId('nav-group-Settings')).toBeVisible()
  await expect(page).toHaveURL(/\/punch$/)

  await page.keyboard.press('Control+k')                           // another My Space page, without a reload
  const box = page.getByTestId('command-palette')
  await box.getByRole('combobox').fill('My Documents')
  await box.getByTestId('cp-item').filter({ hasText: 'My Documents' }).first().click()
  await expect(page).toHaveURL(/\/my-documents$/)
  await expect(menu.getByTestId('nav-space-me')).toHaveAttribute('aria-pressed', 'true')
  await expect(menu.getByTestId('nav-group-PayPapers')).toHaveAttribute('aria-expanded', 'true')
})

test("the open page's group opens only while on it; a group closed by hand stays closed", async ({ page, loginAs }) => {
  await loginAs('admin', '/employees')
  const menu = sidebar(page)
  const people = menu.getByTestId('nav-group-People')
  await expect(people).toHaveAttribute('aria-expanded', 'true')
  await expect(menu.locator('a[href="/employees"]')).toHaveAttribute('aria-current', 'page')
  await menu.getByRole('link', { name: 'Dashboard', exact: true }).click()
  await expect(page).toHaveURL(/\/dashboard$/)
  await expect(people).toHaveAttribute('aria-expanded', 'false')
  await expect(menu.locator('a[href="/employees"]')).toHaveCount(0)

  const time = menu.getByTestId('nav-group-Time')
  await time.click()
  await expect(time).toHaveAttribute('aria-expanded', 'true')
  await expect(menu.getByRole('link', { name: 'Shifts', exact: true })).toBeVisible()
  await time.click()
  await expect(time).toHaveAttribute('aria-expanded', 'false')
  await expect(menu.getByRole('link', { name: 'Shifts', exact: true })).toHaveCount(0)
  await page.reload()
  await expect(menu.getByTestId('nav-space-manage')).toHaveAttribute('aria-pressed', 'true')
  await expect(time).toHaveAttribute('aria-expanded', 'false')
})

test('a manager starts in My Space; Exits and Access Review under Manage › People, no Settings; Workflow only as Stand-in While Away', async ({ page, loginAs }) => {
  await loginAs('carol', '/dashboard')
  const menu = sidebar(page)
  await expect(menu.getByTestId('nav-space-me')).toHaveAttribute('aria-pressed', 'true')
  await openMenu(page, { space: 'manage' })
  const people = menu.getByTestId('nav-group-People').locator('xpath=..')
  await expect(people.getByRole('link', { name: 'Exits', exact: true })).toHaveAttribute('href', '/exits')
  await expect(people.getByRole('link', { name: 'Access Review', exact: true })).toHaveAttribute('href', '/access-review')
  await expect(menu.getByTestId('nav-group-Settings')).toHaveCount(0)
  await expect(menu.locator('nav a[href="/workflow"]')).toHaveCount(0)
  const pm = await openProfileMenu(page)
  await expect(pm.getByRole('menuitem', { name: 'Stand-in While Away' })).toHaveAttribute('href', '/workflow?tab=stand-in')
})

test('Ctrl K still finds every page: Roles and Access for HR, Leaving the Company for an employee', async ({ page, loginAs }) => {
  await loginAs('admin', '/dashboard')
  const menu = sidebar(page)
  await expect(menu.getByTestId('nav-space')).toBeVisible()
  await page.keyboard.press('Control+k')
  const box = page.getByTestId('command-palette')
  await expect(box).toBeVisible()
  await box.getByRole('combobox').fill('Roles and')
  const hit = box.getByTestId('cp-item').filter({ hasText: 'Roles and Access' })
  await expect(hit).toHaveAttribute('data-to', '/settings/roles')
  await expect(hit).toContainText('Settings')
  await hit.click()
  await expect(page).toHaveURL(/\/settings\/roles$/)
  await expect(menu.getByTestId('nav-space-manage')).toHaveAttribute('aria-pressed', 'true')
  await expect(menu.getByTestId('nav-group-Settings')).toHaveAttribute('aria-expanded', 'true')
  await expect(menu.locator('a[href="/settings/roles"]')).toHaveAttribute('aria-current', 'page')

  await loginAs('alice', '/dashboard')
  await expect(menu.getByTestId('nav-group-Work')).toBeVisible()
  await page.keyboard.press('Control+k')
  await box.getByRole('combobox').fill('Leaving')
  await expect(box.getByTestId('cp-item').filter({ hasText: 'Leaving the Company' })).toHaveAttribute('data-to', '/my-exit')
  await box.getByRole('combobox').fill('Organisation')
  await expect(box.getByTestId('cp-item')).toHaveCount(0)
})

test('on a phone the menu is the More drawer; a link closes it @mobile', async ({ page, loginAs }) => {
  await loginAs('alice', '/dashboard')
  const menu = await openMenu(page)                                // More, then every group
  await expect(menu).toBeInViewport()
  await menu.getByRole('link', { name: 'My Documents' }).click()
  await expect(page).toHaveURL(/\/my-documents$/)
  await expect(menu).not.toBeInViewport()
  const pm = await openProfileMenu(page)
  await pm.getByTestId('sidebar-leaving-link').click()
  await expect(page).toHaveURL(/\/my-exit$/)
  await expect(menu).not.toBeInViewport()
})
