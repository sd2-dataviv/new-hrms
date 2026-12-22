// UI-001/002/017: the employee's own pages show in the person's language (Hindi; Arabic right to left),
// with no raw message keys left on screen.
import { test, expect, apiAs } from './fixtures.js'
import nav from '../src/i18n/messages/nav.js'
import myassets from '../src/i18n/messages/myassets.js'
import people from '../src/i18n/messages/people.js'
import feed from '../src/i18n/messages/feed.js'
import myexit from '../src/i18n/messages/myexit.js'
import inbox from '../src/i18n/messages/inbox.js'
import tax from '../src/i18n/messages/tax.js'
import journey from '../src/i18n/messages/journey.js'

// a key left untranslated (not part of an e-mail address or a domain)
const RAW_KEY = /(?<![\w.@])(myassets|people|org|feed|myexit|inbox|tax|journey|exp)\.[a-z_]+/
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

// [path, heading texts (any one), a text in the page body]
const PAGES = (l) => [
  ['/my-assets', [nav[l]['nav.my-assets']], myassets[l]['myassets.subtitle']],
  ['/directory', [nav[l]['nav.directory']], people[l]['people.subtitle']],
  ['/org-chart', [nav[l]['nav.org-chart']], people[l]['org.subtitle']],
  ['/feed', [nav[l]['nav.feed']], feed[l]['feed.subtitle']],
  ['/my-exit', [nav[l]['nav.leaving_item']], myexit[l]['myexit.subtitle']],
  ['/inbox', [inbox[l]['inbox.title']], null],
  ['/tax', [tax[l]['tax.title'], tax[l]['tax.na.title']].filter(Boolean), null],
  ['/journeys', [journey[l]['journey.title']], null],
]

async function withLanguage(lang, fn) {
  const alice = await apiAs('alice')
  const me = await (await alice.get('/api/auth/me')).json()
  await alice.put(`/api/employees/${me.id}`, { data: { language: lang } })
  try { await fn() } finally {
    await alice.put(`/api/employees/${me.id}`, { data: { language: 'en' } })
    await alice.dispose()
  }
}

test('the employee pages show in Hindi with no raw keys', async ({ page, loginAs }) => {
  await withLanguage('hi', async () => {
    await loginAs('alice', '/my-assets')
    for (const [path, heads, body] of PAGES('hi')) {
      await page.goto(path)
      await expect(page.locator('html')).toHaveAttribute('lang', 'hi')
      await expect(page.getByRole('heading', { level: 1 }).first()).toContainText(new RegExp(heads.map(esc).join('|')))
      if (body) await expect(page.getByText(body)).toBeVisible()
      await expect(page.locator('main, body').first()).not.toContainText(RAW_KEY)
    }
  })
})

test('the directory and the feed read right to left in Arabic', async ({ page, loginAs }) => {
  await withLanguage('ar', async () => {
    await loginAs('alice', '/directory')
    await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
    await expect(page.getByTestId('dir-q')).toHaveAttribute('placeholder', people.ar['people.search'])
    await page.goto('/feed')
    await expect(page.getByTestId('feed-filter-all')).toHaveText(feed.ar['feed.f.all'])
    await expect(page.locator('body')).not.toContainText(RAW_KEY)
  })
})
