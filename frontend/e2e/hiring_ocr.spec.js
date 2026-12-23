// Roadmap 30 A: a photo resume read by the AI (OCR) in the background; the OCR model on the System Console (57).
// Uses the real vision model on the AI server (about 30 s a page).
import { test, expect, apiAs, canBeRoot, rootToken, rootOff } from './fixtures.js'
import { consoleToken } from './sysConsole.js'
import { tag, hrApplicant } from './recruit.js'

const TAG = tag()
const PHONE = '+91 99201 55443'
let admin

test.beforeAll(async () => { admin = await apiAs('admin') })
test.afterAll(async () => { await admin.dispose() })

/** A phone-camera-like JPEG of a resume: the page rendered and screenshotted. */
async function resumePhoto(browser) {
  const p = await browser.newPage({ viewport: { width: 900, height: 700 } })
  await p.setContent(`<body style="font:24px Arial;padding:30px;transform:rotate(2deg);background:#fdfdf8">
    <h2>CURRICULUM VITAE</h2><div>Name: Prakash Jadhav ${TAG}</div><div>Mobile: ${PHONE}</div>
    <div>City: Pune</div><div>Experience: 6 years CNC operator (Fanuc)</div><div>Expected salary: 28000 per month</div>
    <div>Notice period: 30 days</div></body>`)
  const buf = await p.screenshot({ type: 'jpeg', quality: 70 })
  await p.close()
  return buf
}

test('a photo resume: read by the AI in the background, values to check, the text beside the photo', async ({ page, loginAs, browser }) => {
  test.setTimeout(300_000)
  const a = await hrApplicant(admin, { name: `OCR ${TAG}`, email: `ocr.${TAG}@example.com` })
  const id = a.applicant?.id ?? a.id
  await loginAs('admin', `/hiring/applicants/${id}`)
  await page.getByTestId('applicant-upload-file').setInputFiles({ name: `cv-${TAG}.jpg`, mimeType: 'image/jpeg', buffer: await resumePhoto(browser) })
  await page.getByTestId('applicant-upload').click()
  await expect(page.getByTestId('applicant-parse-status')).toHaveText('Reading the photo…')
  await expect(page.getByTestId('applicant-parse-status')).toHaveText('Read: to check', { timeout: 240_000 })   // the page polls
  await expect(page.getByTestId('applicant-parse-how')).toContainText('from a photo by')
  await expect(page.getByTestId('ocr-check-phone')).toBeVisible()
  await expect(page.locator('#apf-phone')).toHaveValue(/99201\s?55443/)
  await expect(page.locator('#apf-experience_years')).toHaveValue('6')
  const text = page.getByTestId('applicant-ocr-text')
  await text.locator('summary').click()
  await expect(text).toContainText('Prakash Jadhav')
  await expect(page.getByTestId('applicant-file-preview').locator('img')).toBeVisible()
})

test('System Console: the model that reads photos can be chosen and set back to Auto; HR sees it read-only', async ({ page, loginAs }) => {
  test.skip(!canBeRoot(), 'needs the system root')
  const ai = { timeout: 30_000 }                             // each save may ask the AI server for its models
  try {
    await consoleToken(page, rootToken())
    await page.goto('/system?tab=settings&card=ai')
    const pick = page.getByTestId('set-ai-ocr').locator('#set-ai-ocr-model')
    await expect(pick).toBeVisible(ai)
    if (await pick.inputValue()) {                          // a run cut short may have left one pinned
      await pick.selectOption('')
      await expect(pick).toHaveValue('', ai)
      await expect(pick).toBeEnabled(ai)
    }
    await expect(pick.locator('option').first()).toHaveText(/^Auto \(.+\)$/)
    const names = await pick.locator('option').evaluateAll((os) => os.slice(1).map((o) => o.value))
    expect(names.length).toBeGreaterThan(0)
    await pick.selectOption(names[names.length - 1])
    await expect(page.getByText(`Saved: photos are read by ${names[names.length - 1]}`)).toBeVisible(ai)
    await expect(pick).toBeEnabled(ai)
    await pick.selectOption('')
    await expect(pick).toHaveValue('', ai)
    await expect(pick).toBeEnabled(ai)
  } finally {
    rootOff()
  }
  await loginAs('admin', '/llm-query')
  await page.getByRole('button', { name: 'AI settings' }).click()
  await expect(page.getByTestId('ai-ocr')).toContainText('Auto', ai)
  await expect(page.locator('#ai-ocr-model, #set-ai-ocr-model')).toHaveCount(0)
})
