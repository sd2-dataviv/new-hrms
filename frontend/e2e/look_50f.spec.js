// Step F (Calm Light): a light menu, indigo brand, flat cards; colours are read from the CSS tokens, not fixed
import AxeBuilder from '@axe-core/playwright'
import { test, expect, openMenu, sidebar } from './fixtures.js'

const token = (page, name) => page.evaluate((n) => getComputedStyle(document.documentElement).getPropertyValue(`--${n}`).trim(), name)
const rgb = async (page, name) => `rgb(${(await token(page, name)).split(/[\s,]+/).join(', ')})`
const hex = async (page, name) => `#${(await token(page, name)).split(/[\s,]+/).map((c) => Number(c).toString(16).padStart(2, '0')).join('')}`
const luminance = (css) => {
  const [r, g, b, a = 1] = css.match(/[\d.]+/g).map(Number)
  const lin = (c) => { const s = c / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }
  return a === 0 ? 0 : 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
}
const IGNORE = [/Download the React DevTools/, /favicon/, /\[vite\]/, /service worker/i, /net::ERR_ABORTED/]

function watchErrors(page) {
  const errors = []
  page.on('console', (m) => { if (m.type() === 'error' && !IGNORE.some((r) => r.test(m.text()))) errors.push(m.text()) })
  page.on('pageerror', (e) => errors.push(String(e)))
  return errors
}

async function settle(page) {
  await expect(page.locator('main')).toBeVisible()
  await page.waitForLoadState('networkidle', { timeout: 15_000 }).catch(() => {})
  await page.waitForTimeout(500)
}

async function shoot(page, name) {
  const path = test.info().outputPath(`${name}.png`)
  await page.screenshot({ path, fullPage: true })
  await test.info().attach(name, { path, contentType: 'image/png' })
}

// axe colour-contrast on the main menu and the top bar only
async function contrastOfShell(page) {
  await page.evaluate(() => {
    document.querySelector('[data-testid="profile-menu-button"]').closest('aside').setAttribute('data-look-check', 'menu')
    document.querySelector('[data-testid="cp-open"]').closest('header').setAttribute('data-look-check', 'top')
    document.querySelector('[data-testid="mobile-tabbar"]')?.setAttribute('data-look-check', 'tabs')
  })
  const r = await new AxeBuilder({ page }).include('[data-look-check]').withRules(['color-contrast']).analyze()
  const checked = r.passes.reduce((n, v) => n + v.nodes.length, 0)
  expect(checked, 'axe checked no text in the menu and top bar').toBeGreaterThan(10)
  return r.violations.flatMap((v) => v.nodes.map((n) => `${n.target.join(' ')} :: ${(n.any[0]?.message || v.help).slice(0, 160)}`))
}

test('HR dashboard: a light menu, the open page in the brand tint, the space pick on white', async ({ page, loginAs }) => {
  await loginAs('admin', '/dashboard')
  const menu = sidebar(page)
  await expect(menu.getByTestId('profile-menu-button')).toBeVisible()
  const bg = await menu.evaluate((el) => getComputedStyle(el).backgroundColor)
  expect(luminance(bg), `menu background ${bg}`).toBeGreaterThan(0.85)

  const active = menu.locator('a[aria-current="page"]')
  await expect(active).toHaveAttribute('href', '/dashboard')
  await expect(active).toHaveCSS('background-color', await rgb(page, 'brand-50'))
  await expect(active).toHaveCSS('color', await rgb(page, 'brand-700'))

  await expect(menu.getByTestId('nav-space')).toHaveCSS('background-color', await rgb(page, 'slate-100'))
  const picked = menu.getByTestId('nav-space-manage')
  await expect(picked).toHaveAttribute('aria-pressed', 'true')
  await expect(picked).toHaveCSS('background-color', 'rgb(255, 255, 255)')
  await expect(picked).toHaveCSS('color', await rgb(page, 'brand-700'))

  const card = page.locator('main .card').first()
  await expect(card).toBeVisible()
  await expect(card).toHaveCSS('box-shadow', 'none')
  await expect(card).toHaveCSS('border-radius', '14px')
})

test('HR employees: the primary button is brand-600, the table head is small grey text in sentence case', async ({ page, loginAs }) => {
  await loginAs('admin', '/employees')
  const primary = page.locator('main .btn-primary').first()
  await expect(primary).toBeVisible()
  await expect(primary).toHaveCSS('background-color', await rgb(page, 'brand-600'))
  await expect(primary).toHaveCSS('color', 'rgb(255, 255, 255)')
  await expect(primary).toHaveCSS('border-radius', '10px')

  const head = page.locator('main .table-head').first()
  await expect(head).toBeVisible()
  await expect(head).toHaveCSS('text-transform', 'none')
  await expect(head).toHaveCSS('font-size', '12px')
  await expect(head).toHaveCSS('color', await rgb(page, 'slate-500'))
  await expect(head).toHaveCSS('background-color', await rgb(page, 'slate-50'))
})

test('the theme colour of the browser bar is the brand colour', async ({ page }) => {
  await page.goto('/login')
  const want = await hex(page, 'brand-600')
  expect(want).toBe('#4f46e5')
  await expect(page.locator('meta[name="theme-color"]')).toHaveAttribute('content', new RegExp(`^${want}$`, 'i'))
})

for (const path of ['/dashboard', '/employees', '/attendance', '/leaves', '/payroll', '/inbox', '/organisation']) {
  test(`HR ${path}: screenshot, no console errors`, async ({ page, loginAs }) => {
    const errors = watchErrors(page)
    await loginAs('admin', path)
    await settle(page)
    await shoot(page, `hr${path.replace(/\//g, '-')}`)
    expect(errors, errors.join('\n')).toEqual([])
  })
}

for (const path of ['/punch', '/dashboard', '/leaves']) {
  test(`employee ${path} on a phone: screenshot, no console errors @mobile`, async ({ page, loginAs }) => {
    const errors = watchErrors(page)
    await loginAs('alice', path)
    await settle(page)
    await shoot(page, `employee-phone${path.replace(/\//g, '-')}`)
    expect(errors, errors.join('\n')).toEqual([])
  })
}

test('HR: the whole menu and the top bar pass axe colour contrast', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1280, height: 2400 })          // every open group on screen, so axe sees it
  await loginAs('admin', '/dashboard')
  await openMenu(page, { space: 'manage' })
  expect(await contrastOfShell(page)).toEqual([])
  await openMenu(page, { space: 'me' })
  expect(await contrastOfShell(page)).toEqual([])
})

test('employee: the whole menu and the top bar pass axe colour contrast', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1280, height: 1600 })
  await loginAs('alice', '/dashboard')
  await openMenu(page)
  expect(await contrastOfShell(page)).toEqual([])
})

test('employee on a phone: the menu drawer, top bar and tab bar pass axe colour contrast @mobile', async ({ page, loginAs }) => {
  await loginAs('alice', '/dashboard')
  await openMenu(page)
  expect(await contrastOfShell(page)).toEqual([])
})
