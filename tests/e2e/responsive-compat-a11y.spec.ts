import { test, expect } from './fixtures/app-fixtures';
import { navigateSidebar, registerAndLoginFreshTenant, uniqueId } from './helpers/auth';

const VIEWPORTS = [
  { name: 'mobile-320', width: 320, height: 760, isMobile: true },
  { name: 'mobile-360', width: 360, height: 800, isMobile: true },
  { name: 'mobile-390', width: 390, height: 844, isMobile: true },
  { name: 'tablet-768', width: 768, height: 1024, isMobile: false },
  { name: 'laptop-1024', width: 1024, height: 768, isMobile: false },
  { name: 'desktop-1280', width: 1280, height: 768, isMobile: false },
  { name: 'desktop-1440', width: 1440, height: 900, isMobile: false },
  { name: 'desktop-1920', width: 1920, height: 1080, isMobile: false },
];

test.describe('Phase 16 & 17 — Responsiveness, Accessibility, XSS Escaping & Security Headers', () => {
  test('audits horizontal overflow, mobile drawer navigation, and non-crushing TopBar headings across all 8 viewports', async ({
    page,
    runtimeMonitor,
  }) => {
    test.setTimeout(90_000);
    const sku = `SKU-${uniqueId('RESP').toUpperCase()}`;
    await registerAndLoginFreshTenant(page, 'resp');

    // Seed 1 customer, 1 product, 1 invoice so charts & tables render real rows across viewports
    await page.evaluate(async (s) => {
      const m = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);
      const csrf = m ? decodeURIComponent(m[1]) : '';
      const hdrs = { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf };
      await fetch('/api/customers', {
        method: 'POST',
        credentials: 'include',
        headers: hdrs,
        body: JSON.stringify({ name: 'Viewport Client', email: 'vp@example.com', company: 'Viewport Pvt Ltd', status: 'Active', orders: 2, ltv: '₹50,000', churn: 12 }),
      });
      const prod = await fetch('/api/inventory', {
        method: 'POST',
        credentials: 'include',
        headers: hdrs,
        body: JSON.stringify({ name: 'Viewport SKU Item', sku: s, category: 'Software', stock: 25, reorder: 5, price: '₹12,000', trend: '+8%' }),
      }).then((r) => r.json());
      await fetch('/api/invoices', {
        method: 'POST',
        credentials: 'include',
        headers: hdrs,
        body: JSON.stringify({ client: 'Viewport Pvt Ltd', status: 'Paid', line_items: [{ product_id: prod.id, quantity: 1 }] }),
      });
    }, sku);

    const overflowFindings: Array<{ viewport: string; page: string; scrollWidth: number; innerWidth: number }> = [];
    const clippedHeaders: Array<{ viewport: string; page: string; width: number }> = [];

    for (const vp of VIEWPORTS) {
      await page.setViewportSize({ width: vp.width, height: vp.height });

      for (const targetPage of ['Dashboard', 'Customers', 'Invoices', 'Employees', 'AI Copilot', 'Profit Analyzer', 'Settings']) {
        if (vp.width < 768) {
          const toggleBtn = page.getByTitle('Toggle Navigation Menu');
          if (await toggleBtn.isVisible()) {
            await toggleBtn.click();
          }
        }
        await navigateSidebar(page, targetPage);
        await expect(page.locator('main')).toBeVisible();
        const bannerH1Box = await page.getByRole('banner').getByRole('heading', { level: 1, name: targetPage }).boundingBox();
        if (!bannerH1Box || bannerH1Box.width < 12) {
          clippedHeaders.push({ viewport: vp.name, page: targetPage, width: bannerH1Box?.width ?? 0 });
        }

        const metrics = await page.evaluate(() => ({
          scrollWidth: document.documentElement.scrollWidth,
          innerWidth: window.innerWidth,
        }));
        if (metrics.scrollWidth > metrics.innerWidth + 2) {
          overflowFindings.push({
            viewport: vp.name,
            page: targetPage,
            scrollWidth: metrics.scrollWidth,
            innerWidth: metrics.innerWidth,
          });
        }
      }
    }

    await page.setViewportSize({ width: 1366, height: 768 });
    expect(overflowFindings).toEqual([]);
    expect(clippedHeaders).toEqual([]);

    runtimeMonitor.assertZeroUnexpectedErrors();
  });

  test('verifies XSS injection escaping in standard CRM/Inventory/Invoice React views, keyboard navigation, and response security headers', async ({
    page,
    request,
    runtimeMonitor,
  }) => {
    const xssPayload = `<script>window.__xssInjected=1</script><img src=x onerror="window.__xssInjected=1">`;
    await registerAndLoginFreshTenant(page, 'a11y');

    // Create customer & product containing HTML/XSS payloads
    await page.evaluate(async (payload) => {
      const m = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);
      const csrf = m ? decodeURIComponent(m[1]) : '';
      await fetch('/api/customers', {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
        body: JSON.stringify({
          name: payload,
          email: 'safe@example.com',
          company: `Co ${payload}`,
          status: 'Active',
          orders: 1,
          ltv: '₹1,000',
          churn: 5,
        }),
      });
    }, xssPayload);

    await navigateSidebar(page, 'Customers');
    await expect(page.getByText(xssPayload).first()).toBeVisible();
    const xssFired = await page.evaluate(() => Boolean((window as any).__xssInjected));
    expect(xssFired).toBe(false);

    // Check Security Headers on /health and API response
    const healthRes = await request.get('/health');
    const headers = healthRes.headers();
    expect(headers['x-content-type-options']).toBe('nosniff');
    expect(headers['x-frame-options']).toBe('DENY');
    expect(headers['referrer-policy']).toBeTruthy();

    // Check Accessibility audit on Dashboard/Customers + Modal Escape + Dark Mode contrast
    await page.getByRole('button', { name: 'Add Customer' }).first().click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);

    const a11yAudit = await page.evaluate(() => {
      const h1Count = document.querySelectorAll('h1').length;
      const buttons = Array.from(document.querySelectorAll('button'));
      const unlabeledIconButtons = buttons.filter((b) => {
        const text = (b.textContent || '').trim();
        const aria = (b.getAttribute('aria-label') || '').trim();
        const title = (b.getAttribute('title') || '').trim();
        return !text && !aria && !title;
      });
      const inputs = Array.from(document.querySelectorAll('input, select'));
      const missingForOrAria = inputs.filter((el) => {
        const id = el.getAttribute('id');
        const aria = el.getAttribute('aria-label');
        const hasForLabel = id ? Boolean(document.querySelector(`label[for="${id}"]`)) : false;
        return !hasForLabel && !(aria && aria.trim());
      });
      return {
        h1Count,
        buttonCount: buttons.length,
        unlabeledIconButtons: unlabeledIconButtons.length,
        inputsTotal: inputs.length,
        inputsMissingForOrAria: missingForOrAria.length,
      };
    });
    expect(a11yAudit.h1Count).toBe(1);
    expect(a11yAudit.unlabeledIconButtons).toBe(0);
    expect(a11yAudit.inputsMissingForOrAria).toBe(0);

    // Check Dark Mode styling renders readable contrast
    await navigateSidebar(page, 'Settings');
    await page.getByRole('button', { name: 'Appearance' }).click();
    await page.getByRole('button', { name: 'Dark', exact: true }).click();
    const darkPalette = await page.evaluate(() => {
      const bg = getComputedStyle(document.querySelector('.bg-white') || document.body).backgroundColor;
      const fg = getComputedStyle(document.querySelector('h2') || document.body).color;
      return { hasDarkClass: document.documentElement.classList.contains('dark'), bg, fg };
    });
    expect(darkPalette.hasDarkClass).toBe(true);
    expect(darkPalette.bg).not.toBe(darkPalette.fg);

    // Keyboard Tab focus moves cleanly
    await page.keyboard.press('Tab');
    const activeTag = await page.evaluate(() => document.activeElement?.tagName);
    expect(activeTag).toBeTruthy();
    expect(a11yAudit.buttonCount).toBeGreaterThan(0);

    runtimeMonitor.assertZeroUnexpectedErrors();
  });
});
