import type { Page } from '@playwright/test';
import { test, expect } from './fixtures/app-fixtures';
import {
  loginThroughUi,
  logoutThroughUi,
  makeTestUser,
  navigateSidebar,
  signUpThroughUi,
  uniqueId,
} from './helpers/auth';

async function apiPostJson(page: Page, url: string, body: unknown): Promise<{ status: number; text: string; json: any }> {
  return page.evaluate(
    async ({ u, b }) => {
      const m = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);
      const csrf = m ? decodeURIComponent(m[1]) : '';
      const r = await fetch(u, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
        body: JSON.stringify(b),
      });
      const text = await r.text();
      let json = null;
      try {
        json = JSON.parse(text);
      } catch {}
      return { status: r.status, text, json };
    },
    { u: url, b: body }
  );
}

/**
 * Positive Regression Suite for Resolved Audit Defects (Batches 1, 2, & 3)
 */
test.describe('Audit Defect Remediation Verification (Batches 2 & 3)', () => {
  test('verifies DEF-003, DEF-005..008, DEF-010, DEF-011, DEF-015, and DEF-016 fixes end-to-end', async ({
    page,
    runtimeMonitor,
  }) => {
    test.setTimeout(120_000);
    runtimeMonitor.allowExpectedHttpError(/\/api\/invoices/, [409, 422]);
    runtimeMonitor.allowExpectedHttpError(/\/api\/notifications\/999999/, [404]);
    runtimeMonitor.allowExpectedHttpError(/\/api\/customers\//, [409]);
    runtimeMonitor.allowExpectedConsolePattern(/404|409|422/);

    // DEF-010: Unauthenticated "/" displays public LandingPage without auto-redirecting to /login
    await test.step('DEF-010: Public LandingPage reachability and navigation', async () => {
      await page.goto('/', { waitUntil: 'domcontentloaded' });
      await expect(page.getByRole('button', { name: 'Get Started Free' }).first()).toBeVisible();
      await expect(page.getByRole('heading', { name: 'Welcome back' })).toHaveCount(0);
    });

    // Register & login clean tenant
    const user2 = makeTestUser('defverify');
    await signUpThroughUi(page, user2);
    await loginThroughUi(page, user2.email, user2.password);

    // DEF-003: Real Settings persistence across tabs, refresh, AND logout/login
    await test.step('DEF-003: Real database settings persistence & disabled unavailable security toggles', async () => {
      await navigateSidebar(page, 'Settings');
      await expect(page.getByRole('banner').getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();

      await page.getByLabel('Company Name *').fill('Persisted Brand Corp');
      await page.getByLabel('Website').fill('https://persisted-brand.example.com');
      await page.getByRole('button', { name: 'Save Company Profile' }).click();
      await expect(page.getByText('Company profile saved to database.')).toBeVisible();

      await page.getByRole('button', { name: 'User Profile' }).click();
      await page.getByLabel('Full Name *').fill('Ananya Balasubramanian');
      await page.getByLabel('Job Title / Role').fill('COO');
      await page.getByRole('button', { name: 'Save Profile' }).click();
      await expect(page.getByText('User profile saved to database.')).toBeVisible();

      await page.getByRole('button', { name: 'Appearance' }).click();
      await page.getByRole('button', { name: 'Dark', exact: true }).click();
      await page.getByRole('switch', { name: /Compact Table Layout/ }).click();
      await page.getByRole('button', { name: 'Save Appearance' }).click();
      await expect(page.getByText('Appearance preferences saved to database.')).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.classList.contains('dark'))).toBe(true);

      await page.getByRole('button', { name: 'Security' }).click();
      await expect(page.getByRole('switch', { name: /Two-Factor Authentication/ })).toBeDisabled();
      await expect(page.getByRole('switch', { name: /Enterprise Single Sign-On/ })).toBeDisabled();

      // Survives hard reload
      await page.reload({ waitUntil: 'domcontentloaded' });
      await expect(page.getByRole('banner').getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
      await expect(page.getByLabel('Company Name *')).toHaveValue('Persisted Brand Corp');
      expect(await page.evaluate(() => document.documentElement.classList.contains('dark'))).toBe(true);

      // Survives Logout -> Re-login
      await logoutThroughUi(page);
      await loginThroughUi(page, user2.email, user2.password);
      await navigateSidebar(page, 'Settings');
      await expect(page.getByLabel('Company Name *')).toHaveValue('Persisted Brand Corp');
      await expect(page.getByLabel('Website')).toHaveValue('https://persisted-brand.example.com');
      expect(await page.evaluate(() => document.documentElement.classList.contains('dark'))).toBe(true);

      // Restore Light theme for remaining screenshot/visual clarity checks
      await page.getByRole('button', { name: 'Appearance' }).click();
      await page.getByRole('button', { name: 'Light', exact: true }).click();
      await page.getByRole('button', { name: 'Save Appearance' }).click();
      await expect(page.getByText('Appearance preferences saved to database.')).toBeVisible();
    });

    // Seed Customer, Product, & Employee on clean tenant
    const seededCust = await apiPostJson(page, '/api/customers', {
      name: 'Probe Alpha Customer',
      email: 'probe@example.com',
      company: 'Probe Pvt Ltd',
      status: 'Active',
      orders: 2,
      ltv: '₹50,000',
      churn: 10,
    });
    const seededCust2 = await apiPostJson(page, '/api/customers', {
      name: 'Probe Beta Customer',
      email: 'beta@example.com',
      company: 'Beta Logistics',
      status: 'At Risk',
      orders: 1,
      ltv: '₹5,000',
      churn: 88,
    });
    const seededProd = await apiPostJson(page, '/api/inventory', {
      name: 'Probe Alpha SKU',
      sku: `PROBE-${Date.now()}`,
      category: 'Software',
      stock: 100,
      reorder: 5,
      price: '₹1,000',
      trend: '+5%',
    });
    const seededEmp = await apiPostJson(page, '/api/employees', {
      name: 'Vikram Sethuraman',
      role: 'Staff Engineer',
      dept: 'Engineering',
      salary: '₹1,10,000/mo',
      status: 'Active',
      attendance: 98,
      performance: 95,
    });
    expect(seededCust.status).toBe(200);
    expect(seededCust2.status).toBe(200);
    expect(seededProd.status).toBe(200);
    expect(seededEmp.status).toBe(200);

    // DEF-005: Invoice Idempotency payload mismatch rejected (409/422)
    await test.step('DEF-005: Invoice Idempotency payload mismatch returns 409/422', async () => {
      const idemKey = uniqueId('idem');
      const r1 = await page.evaluate(
        async ({ cid, pid, key }) => {
          const m = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);
          const csrf = m ? decodeURIComponent(m[1]) : '';
          const res = await fetch('/api/invoices', {
            method: 'POST',
            credentials: 'include',
            headers: { 'Content-Type': 'application/json', 'X-Idempotency-Key': key, 'X-CSRF-Token': csrf },
            body: JSON.stringify({ customer_id: cid, client: 'Probe Pvt Ltd', status: 'Pending', line_items: [{ product_id: pid, quantity: 1 }] }),
          });
          return { status: res.status, json: await res.json() };
        },
        { cid: seededCust.json.id, pid: seededProd.json.id, key: idemKey }
      );
      const r2 = await page.evaluate(
        async ({ cid, pid, key }) => {
          const m = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);
          const csrf = m ? decodeURIComponent(m[1]) : '';
          const res = await fetch('/api/invoices', {
            method: 'POST',
            credentials: 'include',
            headers: { 'Content-Type': 'application/json', 'X-Idempotency-Key': key, 'X-CSRF-Token': csrf },
            body: JSON.stringify({ customer_id: cid, client: 'MISMATCHED Client', status: 'Paid', line_items: [{ product_id: pid, quantity: 3 }] }),
          });
          return { status: res.status, json: await res.json() };
        },
        { cid: seededCust.json.id, pid: seededProd.json.id, key: idemKey }
      );
      expect(r1.status).toBe(200);
      expect([400, 409, 422]).toContain(r2.status);
    });

    // DEF-006: Reports financial displays INV-... (not inv_ UUID)
    await test.step('DEF-006: Reports /api/reports/financial displays INV-... sequence number', async () => {
      const invNum = `INV-REP-${uniqueId('R').slice(-5).toUpperCase()}`;
      await apiPostJson(page, '/api/invoices', {
        customer_id: seededCust.json.id,
        invoice_number: invNum,
        client: 'Probe Pvt Ltd',
        status: 'Paid',
        line_items: [{ product_id: seededProd.json.id, quantity: 1 }],
      });
      const finRep = await page.evaluate(async () => {
        const r = await fetch('/api/reports/financial', { credentials: 'include' });
        return { status: r.status, json: await r.json() };
      });
      const rowsStr = JSON.stringify(finRep.json.rows || []);
      expect(rowsStr).toContain(invNum);
      expect(rowsStr).not.toContain('inv_');
    });

    // DEF-007: Non-existent notifications -> 404
    await test.step('DEF-007: Non-existent notification mark-read & delete return 404', async () => {
      const statuses = await page.evaluate(async () => {
        const m = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);
        const csrf = m ? decodeURIComponent(m[1]) : '';
        const r1 = await fetch('/api/notifications/999999/read', { method: 'POST', credentials: 'include', headers: { 'X-CSRF-Token': csrf } });
        const r2 = await fetch('/api/notifications/999999', { method: 'DELETE', credentials: 'include', headers: { 'X-CSRF-Token': csrf } });
        return { read: r1.status, del: r2.status };
      });
      expect(statuses).toEqual({ read: 404, del: 404 });
    });

    // DEF-008: Linked customer deletion returns 409
    await test.step('DEF-008: Linked customer deletion returns 409 Conflict', async () => {
      const fkCust = await apiPostJson(page, '/api/customers', {
        name: 'FK Linked Customer',
        email: `fk_${Date.now()}@example.com`,
        company: `FK Corp ${Date.now()}`,
        status: 'Active',
        orders: 1,
        ltv: '₹1000',
        churn: 10,
      });
      await apiPostJson(page, '/api/invoices', {
        customer_id: fkCust.json.id,
        client: fkCust.json.company,
        status: 'Pending',
        line_items: [{ product_id: seededProd.json.id, quantity: 1 }],
      });
      const delStatus = await page.evaluate(async (cid) => {
        const m = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);
        const csrf = m ? decodeURIComponent(m[1]) : '';
        const r = await fetch(`/api/customers/${cid}`, { method: 'DELETE', credentials: 'include', headers: { 'X-CSRF-Token': csrf } });
        return r.status;
      }, fkCust.json.id);
      expect(delStatus).toBe(409);
    });

    // DEF-016: Working Filters across Customers, Inventory, Invoices, Employees + Single <h1> & A11y
    await test.step('DEF-016: Functional Filters on all 4 pages, single H1 landmarks, aria-labels, and honest Profile', async () => {
      // Customers Filter
      await navigateSidebar(page, 'Customers');
      await page.getByRole('button', { name: 'Filter' }).click();
      await page.locator('#cust-filter-status').selectOption('At Risk');
      await page.getByRole('button', { name: 'Apply Filters' }).click();
      await expect(page.getByText('Filtered view: 1 of')).toBeVisible();
      await page.getByRole('button', { name: 'Clear All' }).click();

      // Inventory Filter
      await navigateSidebar(page, 'Inventory');
      await page.getByRole('button', { name: 'Filter' }).click();
      await page.locator('#inv-filter-status').selectOption('Out of Stock');
      await page.getByRole('button', { name: 'Apply Filters' }).click();
      await expect(page.getByText('No products match your search or active filters.')).toBeVisible();
      await page.getByRole('button', { name: 'Reset Filters' }).click();

      // Invoices Filter
      await navigateSidebar(page, 'Invoices');
      await page.getByRole('button', { name: 'Filter' }).click();
      await page.locator('#inv-ledger-status').selectOption('Paid');
      await page.getByRole('button', { name: 'Apply Filters' }).click();
      await expect(page.getByText('Filtered view: 1 of')).toBeVisible();
      await page.getByRole('button', { name: 'Clear All' }).click();

      // Employees Filter
      await navigateSidebar(page, 'Employees');
      await page.getByRole('button', { name: 'Filter' }).click();
      await page.locator('#emp-filter-dept').selectOption('Sales');
      await page.getByRole('button', { name: 'Apply Filters' }).click();
      await expect(page.getByText('No employees match your filters')).toBeVisible();
      await page.getByRole('button', { name: 'Clear Filters' }).click();

      // Single H1 & zero missing aria-label on icon buttons across Dashboard/Health/Action/Profit
      for (const pLabel of ['Dashboard', 'AI Business Health', 'AI Action Center', 'Profit Analyzer']) {
        await navigateSidebar(page, pLabel);
        const a11yStats = await page.evaluate(() => {
          const h1Count = document.querySelectorAll('h1').length;
          const unlabeledBtns = Array.from(document.querySelectorAll('button')).filter(
            (b) => !(b.textContent || '').trim() && !b.getAttribute('aria-label') && !b.getAttribute('title')
          ).length;
          return { h1Count, unlabeledBtns };
        });
        expect(a11yStats.h1Count, `Expected exactly 1 <h1> on ${pLabel}`).toBe(1);
        expect(a11yStats.unlabeledBtns, `Expected 0 unlabeled buttons on ${pLabel}`).toBe(0);
      }

      // Profile uses genuine workspace data (no fake 2 devices / 2FA Enabled)
      await navigateSidebar(page, 'Profile');
      const profileText = await page.locator('main').innerText();
      expect(profileText).toContain('Ananya Balasubramanian');
      expect(profileText).not.toContain('2 devices');
      expect(profileText).not.toContain('2FA Enabled');
    });

    // DEF-011: Reports/Profit PDF downloads valid .pdf
    await test.step('DEF-011: Profit Analyzer PDF button downloads genuine .pdf document', async () => {
      await navigateSidebar(page, 'Profit Analyzer');
      const [dl] = await Promise.all([
        page.waitForEvent('download'),
        page.getByRole('button', { name: 'PDF' }).click(),
      ]);
      expect(dl.suggestedFilename().toLowerCase()).toMatch(/\.pdf$/);
    });

    // DEF-015: TopBar H1 maintains readable width on 320px mobile & 768px tablet
    await test.step('DEF-015: TopBar H1 non-crushing layout on 320px mobile and 768px tablet', async () => {
      await navigateSidebar(page, 'Dashboard');
      for (const vp of [
        { width: 320, height: 760 },
        { width: 768, height: 1024 },
      ]) {
        await page.setViewportSize(vp);
        const box = await page.getByRole('banner').getByRole('heading', { level: 1, name: 'Dashboard' }).boundingBox();
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(box?.width ?? 0, `TopBar H1 crushed at ${vp.width}px`).toBeGreaterThan(20);
        expect(overflow, `Horizontal overflow at ${vp.width}px`).toBeLessThanOrEqual(2);
      }
      await page.setViewportSize({ width: 1366, height: 768 });
    });

    runtimeMonitor.assertZeroUnexpectedErrors();
  });
});
