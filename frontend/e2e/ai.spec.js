// The AI server: the system admin sets it on the System Console (Settings tab: the live model list, Auto, a
// connection test); HR's AI settings window shows the model in use read-only and can test it.
import { test, expect, canBeRoot, rootToken, rootOff } from './fixtures.js'
import { consoleToken } from './sysConsole.js'

test('HR sees the model in use read-only and can test the connection', async ({ page, loginAs }) => {
  test.setTimeout(240_000)
  await loginAs('admin', '/llm-query')
  await expect(page.getByTestId('ai-model')).toContainText('Model:')
  await page.getByRole('button', { name: 'AI settings' }).click()
  const box = page.getByTestId('ai-settings')
  await expect(box.getByTestId('ai-managed')).toContainText('System Console')
  await expect(box.getByTestId('ai-active')).toContainText('In use:')
  await expect(box.locator('#ai-url, input[type="password"], select')).toHaveCount(0)
  await expect(box.getByRole('radiogroup')).toHaveCount(0)
  await box.getByRole('button', { name: 'Test connection' }).click()
  await expect(box.getByTestId('ai-test')).toContainText('answered', { timeout: 180_000 })
})

test('the system admin sees the server, its models and can test the connection', async ({ page }) => {
  test.skip(!canBeRoot(), 'needs the system root')
  test.setTimeout(240_000)
  try {
    await consoleToken(page, rootToken())
    await page.goto('/system?tab=settings&card=ai')
    const card = page.getByTestId('set-ai')
    await expect(card.locator('#set-ai-url')).toHaveValue(/^(https?:\/\/.*)?$/, { timeout: 60_000 })
    await expect(card.getByTestId('set-ai-active')).toContainText('In use:')
    await expect(card.getByTestId('set-ai-key')).toHaveAttribute('type', 'password')
    await expect(card.getByTestId('set-ai-key')).toHaveValue('')
    // embedding models are listed but can't be picked
    const radios = card.getByRole('radiogroup', { name: 'Models on the Server' }).getByRole('radio')
    expect(await radios.count()).toBeGreaterThan(1)
    await expect(card.getByTestId('set-ai-model-auto')).toBeVisible()
    await card.getByTestId('set-ai-test-run').click()
    await expect(card.getByTestId('set-ai-test')).toContainText('answered', { timeout: 180_000 })
  } finally {
    rootOff()
  }
})

test('employees have no AI settings button', async ({ page, loginAs }) => {
  await loginAs('alice', '/dashboard')
  await page.goto('/llm-query')
  await expect(page.getByRole('button', { name: 'AI settings' })).toHaveCount(0)
})
