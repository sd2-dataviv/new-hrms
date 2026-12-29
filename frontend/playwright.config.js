// End-to-end tests against the suites' own stack (project hrms-runs, never the client's live company):
//   scripts/e2e_stack.sh test <specs>     (from the repo root; sets the variables below)
// E2E_BASE_URL / E2E_API_URL / E2E_FACE_STUB_URL override the defaults.
// To watch a run (2026-11-21), all optional:
//   E2E_HEADED=1        a visible browser window
//   E2E_SLOWMO=400      ms between actions
//   E2E_ONE_WINDOW=1    every test in ONE window, cleaned between tests (e2e/fixtures.js); the default
//                       (a fresh window per test) isolates tests best, so regressions keep it
//   E2E_CHROME=<path>   a browser of your own, e.g. an installed Chrome for Testing
//   E2E_VIDEO=off       no videos (they need Playwright's ffmpeg)
import { defineConfig, devices } from '@playwright/test'

const launchOptions = {
  args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'],
  ...(process.env.E2E_CHROME ? { executablePath: process.env.E2E_CHROME } : {}),
  ...(process.env.E2E_SLOWMO ? { slowMo: Number(process.env.E2E_SLOWMO) } : {}),
}

export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,       // the specs share one database
  workers: 1,
  retries: 0,
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://127.0.0.1:5205',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: process.env.E2E_VIDEO === 'off' ? 'off' : 'retain-on-failure',
    headless: !process.env.E2E_HEADED,
    // localhost is a secure context, so camera and GPS work without HTTPS.
    permissions: ['camera', 'geolocation'],
    geolocation: { latitude: 17.4474, longitude: 78.3762 },   // HITEC City, Hyderabad
    launchOptions,
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] }, grepInvert: /@mobile/ },
    { name: 'mobile', use: { ...devices['Pixel 7'] }, grep: /@mobile/ },
  ],
})
