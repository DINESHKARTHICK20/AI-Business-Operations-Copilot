import fs from 'node:fs';
import path from 'node:path';
import { test as base, expect, type Page } from '@playwright/test';
import {
  getCsrfCookieFromRequest,
  loginThroughUi,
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
 * Open Audit Reproducers + Permanent Batch 1 Traceability Matrix
 *
 * Resolved Batch 1 defect regressions have been permanently converted into positive assertions in:
 * - DEF-001 (Tenant SKU 409 conflict + cross-tenant isolation): crm-inventory-invoices.spec.ts & auth-navigation.spec.ts
 * - DEF-002 (Login 429 lockout + Retry-After + UI banner): auth-navigation.spec.ts & scripts/test_batch1_regressions.py
 * - DEF-004 (0% & multi-item invoice PDF + preview precision): crm-inventory-invoices.spec.ts & scripts/test_batch1_regressions.py
 * - DEF-009 (AI Copilot React JSX escaping + javascript: link guard): employees-analytics-ai-settings.spec.ts
 * - DEF-012 (Zero dummy data for new accounts / restarts): auth-navigation.spec.ts & scripts/test_batch1_regressions.py
 * - DEF-013 (Reports all 6 canonical templates, math, filters & exports): employees-analytics-ai-settings.spec.ts
 * - DEF-014 (Inventory Out of Stock/Critical/Low Stock/In Stock + Dashboard & Notification sync): crm-inventory-invoices.spec.ts
 */
base.describe('Remaining Known Defect Reproducers (Audit Evidence)', () => {
  base('reproduces remaining open UI/API defects cleanly using single disposable tenant setup', async ({
    page,
  }) => {
    base.setTimeout(90_000);
    const records: Record<string, { reproduced_bug: boolean; observed: unknown }> = {};

    // DEF-010: Unauthenticated "/" auto-redirects to LoginPage instead of showing LandingPage
    await base.step('DEF-010: Unauthenticated root "/" LandingPage reachability', async () => {
      await page.goto('/', { waitUntil: 'domcontentloaded' });
      const landingVisible = await page.getByRole('button', { name: 'Get Started Free' }).isVisible().catch(() => false);
      const loginVisible = await page.getByRole('heading', { name: 'Welcome back' }).isVisible();
      records['DEF-010'] = { reproduced_bug: !landingVisible && loginVisible, observed: { landingVisible, loginVisible } };
      expect.soft(landingVisible, 'LandingPage unreachable on "/"; redirected to LoginPage').toBe(true);
    });

    // Register & login clean tenant to probe remaining open defects (DEF-012/001/002/004/009/013 verified in functional suite)
    const user2 = makeTestUser('defprobe');
    await signUpThroughUi(page, user2);
    await loginThroughUi(page, user2.email, user2.password);

    // Execute remaining open reproducers DEF-003, 005, 006, 007, 008, 011, 015, 016
    await base.step('DEF-003: Settings Company persistence across reload', async () => {
      await navigateSidebar(page, 'Settings');
      await expect(page.getByRole('banner').getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
      const companyInput = page.locator('div:has(> label:has-text("Company Name")) input');
      await companyInput.fill('Persisted Brand Corp');
      await page.getByRole('button', { name: 'Save Changes' }).click();
      await expect(page.getByText('Saved').first()).toBeVisible({ timeout: 5000 });
      await page.reload({ waitUntil: 'domcontentloaded' });
      const reloadedVal = await companyInput.inputValue();
      records['DEF-003'] = { reproduced_bug: reloadedVal !== 'Persisted Brand Corp', observed: { reloadedVal } };
      expect.soft(reloadedVal, 'Settings Company edits did not persist across reload').toBe('Persisted Brand Corp');
    });

    // Seed 1 customer and 1 product on clean tenant user2 via UI-authenticated session
    const seededCust = await apiPostJson(page, '/api/customers', {
      name: 'Probe Customer',
      email: 'probe@example.com',
      company: 'Probe Pvt Ltd',
      status: 'Active',
      orders: 2,
      ltv: '₹50,000',
      churn: 10,
    });
    const seededProd = await apiPostJson(page, '/api/inventory', {
      name: 'Probe SKU',
      sku: `PROBE-${Date.now()}`,
      category: 'Software',
      stock: 100,
      reorder: 5,
      price: '₹1,000',
      trend: '+5%',
    });
    expect(seededCust.status).toBe(200);
    expect(seededProd.status).toBe(200);

    await base.step('DEF-005: Invoice Idempotency-Key payload mismatch returns stale 200', async () => {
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
      const reproduced = r1.status === 200 && r2.status === 200 && r2.json?.id === r1.json?.id;
      records['DEF-005'] = { reproduced_bug: reproduced, observed: { r1Status: r1.status, r2Status: r2.status, returnedSameId: r2.json?.id === r1.json?.id } };
      expect.soft([400, 409, 422]).toContain(r2.status);
    });

    await base.step('DEF-006: Reports /api/reports/financial leaks internal UUID inv_... instead of INV-...', async () => {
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
      const hasInvNum = rowsStr.includes(invNum);
      const hasUuid = rowsStr.includes('inv_');
      records['DEF-006'] = { reproduced_bug: !hasInvNum && hasUuid, observed: { hasInvNum, hasUuid, sampleRow: finRep.json.rows?.[0] } };
      expect.soft(rowsStr, 'Reports financial rows expose internal inv_ UUID instead of INV-...').toContain(invNum);
    });

    await base.step('DEF-007: Non-existent / cross-tenant notification mark-read & delete return 200 instead of 404', async () => {
      const statuses = await page.evaluate(async () => {
        const m = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);
        const csrf = m ? decodeURIComponent(m[1]) : '';
        const r1 = await fetch('/api/notifications/999999/read', { method: 'POST', credentials: 'include', headers: { 'X-CSRF-Token': csrf } });
        const r2 = await fetch('/api/notifications/999999', { method: 'DELETE', credentials: 'include', headers: { 'X-CSRF-Token': csrf } });
        return { read: r1.status, del: r2.status };
      });
      records['DEF-007'] = { reproduced_bug: statuses.read === 200 && statuses.del === 200, observed: statuses };
      expect.soft(statuses, 'Notifications endpoints returned 200 for nonexistent ID').toEqual({ read: 404, del: 404 });
    });

    await base.step('DEF-008: SQLite linked customer deletion returns 200 instead of 409 Conflict', async () => {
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
      records['DEF-008'] = { reproduced_bug: delStatus === 200, observed: { delStatus } };
      expect.soft(delStatus, 'SQLite permitted deletion of customer with linked invoice').toBe(409);
    });

    await base.step('DEF-016: Inert Filter buttons & A11y duplicate-H1 / missing-aria telemetry', async () => {
      await navigateSidebar(page, 'Customers');
      const domBefore = await page.locator('main').innerHTML();
      await page.getByRole('button', { name: 'Filter' }).click();
      const domAfter = await page.locator('main').innerHTML();
      await navigateSidebar(page, 'AI Business Health');
      const a11yStats = await page.evaluate(() => {
        const h1Count = document.querySelectorAll('h1').length;
        const unlabeledBtns = Array.from(document.querySelectorAll('button')).filter(
          (b) => !(b.textContent || '').trim() && !b.getAttribute('aria-label') && !b.getAttribute('title')
        ).length;
        return { h1Count, unlabeledBtns };
      });
      await navigateSidebar(page, 'Profile');
      const profileText = await page.locator('main').innerText();
      const profileHasFake2Devices = profileText.includes('2 devices') || profileText.includes('2FA Enabled');
      const obs = {
        customersFilterButtonMutatesDom: domBefore !== domAfter,
        businessHealthH1Count: a11yStats.h1Count,
        dashboardUnlabeledIconButtons: a11yStats.unlabeledBtns,
        profileHasHardcodedValues: profileHasFake2Devices,
      };
      records['DEF-016'] = { reproduced_bug: !obs.customersFilterButtonMutatesDom && obs.businessHealthH1Count > 1, observed: obs };
      expect.soft(obs.customersFilterButtonMutatesDom, 'Customers Filter button had zero DOM/UI effect').toBe(true);
      expect.soft(obs.businessHealthH1Count, 'Multiple <h1> landmarks on Business Health page').toBe(1);
    });

    await base.step('DEF-011: Reports/Profit PDF button exports .html instead of .pdf', async () => {
      await navigateSidebar(page, 'Profit Analyzer');
      const [dl] = await Promise.all([
        page.waitForEvent('download'),
        page.getByRole('button', { name: 'PDF' }).click(),
      ]);
      const filename = dl.suggestedFilename();
      records['DEF-011'] = { reproduced_bug: !filename.toLowerCase().endsWith('.pdf'), observed: { filename } };
      expect.soft(filename.toLowerCase(), `Downloaded ${filename} instead of .pdf`).toMatch(/\.pdf$/);
    });

    await base.step('DEF-015: TopBar H1 heading crushes to width=0 at tablet 768px viewport', async () => {
      await navigateSidebar(page, 'Dashboard');
      await page.setViewportSize({ width: 768, height: 1024 });
      const box = await page.getByRole('banner').getByRole('heading', { level: 1, name: 'Dashboard' }).boundingBox();
      await page.setViewportSize({ width: 1366, height: 768 });
      const width = box?.width ?? 0;
      records['DEF-015'] = { reproduced_bug: width < 2, observed: { tablet768HeadingWidth: width } };
      expect.soft(width, 'TopBar H1 heading crushed to width=0 on 768px tablet').toBeGreaterThan(20);
    });

    const outPath = path.join(process.cwd(), 'test-results', 'defect_probes_summary.json');
    fs.writeFileSync(outPath, JSON.stringify(records, null, 2), 'utf8');
  });
});
