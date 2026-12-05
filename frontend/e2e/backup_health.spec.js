// Roadmap 31: System health shows the backup container's results (seeded into app_settings here, as the
// container writes them), and the warnings. Needs E2E_DB_CONTAINER; the rows are removed afterwards.
import { test, expect, dbValue } from './fixtures.js'

const iso = (hoursAgo) => new Date(Date.now() - hoursAgo * 3600_000).toISOString().replace(/\.\d+Z$/, 'Z')
const put = (key, data) => dbValue(`insert into app_settings (key, value, updated_at) values ('monitor.backup.${key}', '${JSON.stringify(data)}', now())
  on conflict (key) do update set value = excluded.value`)
const clear = () => dbValue("delete from app_settings where key like 'monitor.backup.%'")

test.skip(!process.env.E2E_DB_CONTAINER, 'needs E2E_DB_CONTAINER')
test.afterEach(() => clear())

test('no backup service: "Not set up"', async ({ page, loginAs }) => {
  clear()
  await loginAs('admin', '/integrations?tab=health')
  const card = page.getByTestId('health-backup')
  await expect(card).toContainText('Not set up')
})

test('a good encrypted backup with a passed test restore, then a failed run and no encryption', async ({ page, loginAs }) => {
  put('run', { at: iso(2), ok: true, set: 'hrms-20261202-013000', step: 'done', seconds: 4, encrypted: true, copied: false })
  put('last_ok', { at: iso(2), set: 'hrms-20261202-013000', db_bytes: 2111560, docs_bytes: 329, documents: 3, encrypted: true, keep_days: 30, copied: false })
  put('restore_check', { at: iso(2), ok: true, set: 'hrms-20261202-013000', seconds: 6, tables: 219, rows: 26741, documents: 3, error: '' })
  await loginAs('admin', '/integrations?tab=health')
  const card = page.getByTestId('health-backup')
  await expect(card).toContainText('Nightly backup OK')
  await expect(card).toContainText('hrms-20261202-013000')
  await expect(card).toContainText('Encrypted')
  await expect(page.getByTestId('health-restore-check')).toContainText('Passed: 219 tables, 26741 rows, 3 files')

  put('run', { at: iso(1), ok: false, set: 'hrms-20261202-153000', step: 'database', exit: 1, encrypted: false })
  put('last_ok', { at: iso(2), set: 'hrms-20261202-013000', documents: 3, encrypted: false })
  await page.getByRole('button', { name: 'Refresh' }).click()
  await expect(card).toContainText('Last backup failed')
  await expect(card).toContainText('Failed at: database')
  await expect(page.getByTestId('health-backup-unencrypted')).toContainText('BACKUP_KEY')
})
