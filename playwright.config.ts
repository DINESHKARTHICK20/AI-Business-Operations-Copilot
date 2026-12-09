import { defineConfig, devices } from '@playwright/test';

const dbMode = (process.env.PLAYWRIGHT_DB_MODE || 'sqlite').toLowerCase();
const defaultFrontendPort = dbMode === 'mysql' ? '5180' : '5179';
const frontendPort = Number(process.env.PLAYWRIGHT_FRONTEND_PORT || defaultFrontendPort);
const baseURL = process.env.PLAYWRIGHT_BASE_URL || `http://127.0.0.1:${frontendPort}`;

export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  expect: {
    timeout: 10_000,
  },
  globalTimeout: 20 * 60 * 1000,
  outputDir: process.env.PLAYWRIGHT_OUTPUT_DIR || 'test-results/run-artifacts',
  reporter: [
    ['list'],
    ['html', { outputFolder: 'playwright-report', open: 'never' }],
  ],
  globalSetup: './tests/e2e/global-setup.ts',
  use: {
    baseURL,
    headless: process.env.PLAYWRIGHT_HEADLESS !== '0',
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    video: 'off',
    actionTimeout: 10_000,
    navigationTimeout: 15_000,
  },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
      },
    },
    ...(process.env.PLAYWRIGHT_ALL_BROWSERS === '1'
      ? [
          {
            name: 'firefox',
            use: {
              ...devices['Desktop Firefox'],
            },
          },
          {
            name: 'webkit',
            use: {
              ...devices['Desktop Safari'],
            },
          },
        ]
      : []),
  ],
  webServer: {
    command: 'node tests/e2e/test-server.mjs',
    url: `${baseURL}/health`,
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
