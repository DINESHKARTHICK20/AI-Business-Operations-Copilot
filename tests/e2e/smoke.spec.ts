import fs from 'node:fs';
import path from 'node:path';
import { test, expect } from './fixtures/app-fixtures';

test.describe('Playwright Setup & Read-Only Smoke Verification', () => {
  test('verifies Chromium launch, isolated health, page render, title, and console error capture', async ({
    page,
    request,
    runtimeMonitor,
  }) => {
    // 1. Verify isolated test database manifest exists and targets test-results SQLite only.
    const manifestPath = path.join(
      process.cwd(),
      'test-results',
      '.isolated-db',
      'isolation-manifest.json'
    );
    expect(fs.existsSync(manifestPath)).toBe(true);
    const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8')) as {
      isolated: boolean;
      dbMode?: string;
      useMysql: boolean;
      disableDotenv: boolean;
      databaseName?: string;
      dbEngine: string;
      dbRelativePath: string;
      frontendPort: number;
      backendPort: number;
    };
    const expectedMode = (process.env.PLAYWRIGHT_DB_MODE || 'sqlite').toLowerCase();
    expect(manifest.isolated).toBe(true);
    expect(manifest.disableDotenv).toBe(true);
    expect(manifest.frontendPort).not.toBe(5173);
    expect(manifest.backendPort).not.toBe(8000);
    expect(manifest.dbRelativePath).not.toContain('bizops_staging');
    if (expectedMode === 'mysql') {
      expect(manifest.useMysql).toBe(true);
      expect(manifest.dbEngine).toBe('mysql');
      expect(manifest.databaseName).toBe('bizops_test');
    } else {
      expect(manifest.useMysql).toBe(false);
      expect(manifest.dbEngine).toBe('sqlite');
      expect(manifest.dbRelativePath.startsWith('test-results/')).toBe(true);
    }

    // 2. Verify /health responds cleanly through the isolated Vite -> FastAPI proxy.
    const healthResponse = await request.get('/health');
    expect(healthResponse.status()).toBe(200);
    const healthJson = (await healthResponse.json()) as {
      status: string;
      database: string;
      models?: Record<string, boolean>;
    };
    expect(healthJson.status).toBe('healthy');
    expect(healthJson.database).toBe('connected');
    expect(healthJson.models).toEqual({
      customer_churn: true,
      sales_forecast: true,
      inventory_demand: true,
    });

    // 3. Navigate read-only to the application root and confirm public LandingPage -> /login flow.
    await page.goto('/', { waitUntil: 'domcontentloaded' });
    await expect(page).toHaveTitle('AI Business Operations Copilot');
    await expect(page.locator('#root')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Get Started Free' }).first()).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Welcome back' })).toHaveCount(0);
    await page.getByRole('button', { name: 'Sign In', exact: true }).first().click();
    await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible();

    // 4. Confirm browser console error capture actively intercepts console.error messages.
    const probeToken = '__playwright_console_capture_probe__';
    runtimeMonitor.allowExpectedConsolePattern(probeToken);
    await page.evaluate((msg) => console.error(msg), probeToken);
    expect(
      runtimeMonitor.consoleErrors.some((entry) => entry.text.includes(probeToken))
    ).toBe(true);

    // 5. Confirm zero unexpected console errors, pageerrors, or failed network requests occurred.
    runtimeMonitor.assertZeroUnexpectedErrors();
  });
});
