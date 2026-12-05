// The AI settings window: the live model list from the Ollama server, Auto, and a connection test.
import { test, expect } from './fixtures.js'

test('HR sees the server, its models and can test the connection', async ({ page, loginAs }) => {
  test.setTimeout(240_000)
  await loginAs('admin', '/llm-query')
  await expect(page.getByTestId('ai-model')).toContainText('Model:')
  await page.getByRole('button', { name: 'AI settings' }).click()
  const box = page.getByTestId('ai-settings')
  await expect(box.locator('#ai-url')).toHaveValue(/^https?:\/\//)
  await expect(box.getByTestId('ai-active')).toContainText('In use:')
  await expect(box.getByRole('radio', { name: 'Auto' }).or(box.getByLabel('Auto'))).toBeVisible()
  // Embedding models are listed but can't be picked
  const radios = box.getByRole('radiogroup', { name: 'AI model' }).getByRole('radio')
  expect(await radios.count()).toBeGreaterThan(1)
  await box.getByRole('button', { name: 'Test connection' }).click()
  await expect(box.getByTestId('ai-test')).toContainText('answered', { timeout: 180_000 })
})

test('employees have no AI settings button', async ({ page, loginAs }) => {
  await loginAs('alice', '/dashboard')
  await page.goto('/llm-query')
  await expect(page.getByRole('button', { name: 'AI settings' })).toHaveCount(0)
})
