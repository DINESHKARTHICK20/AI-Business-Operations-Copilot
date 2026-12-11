import { test, expect } from './fixtures/app-fixtures';
import {
  loginThroughUi,
  logoutThroughUi,
  makeTestUser,
  navigateSidebar,
  registerAndLoginFreshTenant,
  signUpThroughUi,
  uniqueId,
} from './helpers/auth';

test.describe('Phase 3 & 4 — Authentication, Session Security, and Navigation', () => {
  test('validates SignUp form constraints, duplicate email rejection, and clean workspace creation', async ({
    page,
    runtimeMonitor,
  }) => {
    runtimeMonitor.allowExpectedHttpError(/\/api\/auth\/register/, [400, 409]);
    runtimeMonitor.allowExpectedConsolePattern(/400|409/);

    await page.goto('/', { waitUntil: 'domcontentloaded' });
    await expect(page.getByRole('button', { name: 'Get Started Free' }).first()).toBeVisible();
    await page.getByRole('button', { name: 'Sign In', exact: true }).first().click();
    await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible();
    await page.getByRole('button', { name: 'Create Account' }).click();
    await expect(page.getByRole('heading', { name: 'Create your account' })).toBeVisible();

    const submitBtn = page.getByRole('button', { name: 'Create Account' });
    // Empty submit disabled
    await expect(submitBtn).toBeDisabled();

    // Short password & mismatched confirm keep submit disabled and show mismatch hint
    await page.getByPlaceholder('Enter your full name').fill('Test Operator');
    await page.getByPlaceholder('Your company name').fill('Test Ops LLC');
    await page.locator('select').selectOption('SaaS');
    await page.getByPlaceholder('you@company.com').fill(`short_${Date.now()}@example.com`);
    await page.getByPlaceholder('Min. 12 characters').fill('short');
    await page.getByPlaceholder('Repeat password').fill('mismatch');
    await expect(page.getByText('Passwords do not match')).toBeVisible();
    await expect(submitBtn).toBeDisabled();

    // Common weak password (12+ chars) triggers validation on submit
    const fresh = makeTestUser('weakchk');
    await page.getByPlaceholder('you@company.com').fill(fresh.email);
    await page.getByPlaceholder('Min. 12 characters').fill('password123456');
    await page.getByPlaceholder('Repeat password').fill('password123456');
    await page.locator('#agree').check();
    await expect(submitBtn).toBeEnabled();
    await submitBtn.click();
    await expect(page.getByText(/Password is too common/)).toBeVisible();

    // Invalid email blocked client-side when submitted directly without native constraint stopping or fill valid email first then invalid
    await page.getByPlaceholder('Min. 12 characters').fill(fresh.password);
    await page.getByPlaceholder('Repeat password').fill(fresh.password);
    await submitBtn.click();
    await expect(page.getByText('Account created successfully. Redirecting to sign in...')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible({ timeout: 10000 });

    // Login lands on completely empty clean dashboard (even for user id=1)
    await loginThroughUi(page, fresh.email, fresh.password);
    await expect(page.getByRole('banner').getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Revenue Overview' })).toBeVisible();
    await expect(page.getByText('No revenue data recorded')).toBeVisible();
    await expect(page.getByText('No product sales yet')).toBeVisible();

    const emptyWorkspaceState = await page.evaluate(async () => {
      const [me, stats, custs, prods, invs, emps] = await Promise.all([
        fetch('/api/auth/me', { credentials: 'include' }).then((r) => r.json()),
        fetch('/api/dashboard/stats', { credentials: 'include' }).then((r) => r.json()),
        fetch('/api/customers', { credentials: 'include' }).then((r) => r.json()),
        fetch('/api/inventory', { credentials: 'include' }).then((r) => r.json()),
        fetch('/api/invoices', { credentials: 'include' }).then((r) => r.json()),
        fetch('/api/employees', { credentials: 'include' }).then((r) => r.json()),
      ]);
      return {
        userId: me?.id ?? me?.user?.id,
        kpis: stats?.kpis,
        custCount: Array.isArray(custs) ? custs.length : -1,
        prodCount: Array.isArray(prods) ? prods.length : -1,
        invCount: Array.isArray(invs) ? invs.length : -1,
        empCount: Array.isArray(emps) ? emps.length : -1,
      };
    });
    expect(emptyWorkspaceState.custCount).toBe(0);
    expect(emptyWorkspaceState.prodCount).toBe(0);
    expect(emptyWorkspaceState.invCount).toBe(0);
    expect(emptyWorkspaceState.empCount).toBe(0);
    expect(emptyWorkspaceState.kpis?.today_revenue).toBe('₹0');
    expect(emptyWorkspaceState.kpis?.monthly_revenue).toBe('₹0');
    expect(emptyWorkspaceState.kpis?.active_customers).toBe('0');
    expect(emptyWorkspaceState.kpis?.pending_orders).toBe('0');
    expect(emptyWorkspaceState.kpis?.inventory_health).toBe('0%');
    expect(emptyWorkspaceState.kpis?.business_health).toBe('0/100');

    // Logout & attempt duplicate email registration
    await logoutThroughUi(page);
    await page.getByRole('button', { name: 'Create Account' }).click();
    await page.getByPlaceholder('Enter your full name').fill(fresh.name);
    await page.getByPlaceholder('Your company name').fill(fresh.company);
    await page.locator('select').selectOption('SaaS');
    await page.getByPlaceholder('you@company.com').fill(fresh.email);
    await page.getByPlaceholder('Min. 12 characters').fill(fresh.password);
    await page.getByPlaceholder('Repeat password').fill(fresh.password);
    await page.locator('#agree').check();
    await page.getByRole('button', { name: 'Create Account' }).click();
    await expect(page.getByText(/An account with this email already exists/)).toBeVisible();

    runtimeMonitor.assertZeroUnexpectedErrors();
  });

  test('validates Login errors, generic anti-enumeration messages, password toggle, Remember Me, Forgot Password, and Unicode >72 byte passphrases', async ({
    page,
    request,
    browserName,
    runtimeMonitor,
  }) => {
    runtimeMonitor.allowExpectedUnauthorized(/\/api\/auth\/login/);
    runtimeMonitor.allowExpectedHttpError(/\/api\/auth\/login/, [401, 429]);
    runtimeMonitor.allowExpectedHttpError(/\/api\/customers/, [403]);
    runtimeMonitor.allowExpectedConsolePattern(/401|403|429/);

    const longUnicodePass = `CaféOps🔐_${uniqueId('u')}_${'A'.repeat(68)}!`;
    const user = makeTestUser('loginsec', { password: longUnicodePass });
    await signUpThroughUi(page, user);

    // Password visibility toggle
    const passInput = page.getByPlaceholder('Enter your password');
    await expect(passInput).toHaveAttribute('type', 'password');
    await page.getByRole('button', { name: 'Show password' }).click();
    await expect(passInput).toHaveAttribute('type', 'text');
    await page.getByRole('button', { name: 'Hide password' }).click();
    await expect(passInput).toHaveAttribute('type', 'password');

    // Forgot password link shows static admin message
    await page.getByText('Forgot password?').click();
    await expect(page.getByText('Please contact your administrator to reset your account password.')).toBeVisible();

    // Generic error parity: wrong password on existing account vs nonexistent email
    await page.getByPlaceholder('you@company.com').fill(user.email);
    await passInput.fill('WrongPassword!2026');
    await page.getByRole('button', { name: 'Sign In' }).click();
    const existingErr = await page.locator('text=Invalid email or password').textContent();

    await page.getByPlaceholder('you@company.com').fill(`no_such_${Date.now()}@example.com`);
    await passInput.fill('WrongPassword!2026');
    await page.getByRole('button', { name: 'Sign In' }).click();
    const nonexistentErr = await page.locator('text=Invalid email or password').textContent();
    expect(existingErr).toEqual(nonexistentErr);

    // Remember Me stores email only (never password or session token) and prefills after logout + reload
    await page.getByPlaceholder('you@company.com').fill(user.email);
    await passInput.fill(user.password);
    await page.locator('#remember').check();
    const [loginRes] = await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/auth/login') && r.request().method() === 'POST'),
      page.getByRole('button', { name: 'Sign In' }).click(),
    ]);
    expect(loginRes.status()).toBe(200);
    await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible({ timeout: 10000 });

    const lsDump = await page.evaluate(() => ({ ...localStorage }));
    expect(lsDump.bizops_remembered_email).toBe(user.email);
    expect(JSON.stringify(lsDump)).not.toContain(user.password);
    expect(lsDump.bizops_session_token).toBeUndefined();

    // Verify raw HTTP Set-Cookie headers across ALL browsers (including WinCairo WebKit where
    // Playwright's context.cookies() inspector reports SameSite="None" despite SameSite=lax wire header).
    const setCookieHeaders = (await loginRes.headersArray())
      .filter((h) => h.name.toLowerCase() === 'set-cookie')
      .map((h) => h.value);
    const rawSessionHeader = setCookieHeaders.find((v) => v.startsWith('session_token='));
    const rawCsrfHeader = setCookieHeaders.find((v) => v.startsWith('csrf_token='));
    expect(rawSessionHeader).toBeDefined();
    expect(rawSessionHeader).toMatch(/;\s*HttpOnly/i);
    expect(rawSessionHeader).toMatch(/;\s*SameSite=lax/i);
    expect(rawSessionHeader).toMatch(/;\s*Path=\//i);
    expect(rawCsrfHeader).toBeDefined();
    expect(rawCsrfHeader).not.toMatch(/;\s*HttpOnly/i);
    expect(rawCsrfHeader).toMatch(/;\s*SameSite=lax/i);

    const browserCookies = await page.context().cookies();
    const sessionCookie = browserCookies.find((c) => c.name === 'session_token');
    expect(sessionCookie).toBeDefined();
    expect(sessionCookie?.httpOnly).toBe(true);
    const csrfCookie = browserCookies.find((c) => c.name === 'csrf_token');
    expect(csrfCookie).toBeDefined();
    expect(csrfCookie?.httpOnly).toBe(false);

    // Chromium and Firefox expose parsed SameSite="Lax" cleanly via context.cookies(); WinCairo WebKit
    // omits SameSite in its libcurl cookie jar inspector so we also assert server-side CSRF rejection below.
    if (browserName !== 'webkit') {
      expect(sessionCookie?.sameSite).toBe('Lax');
      expect(csrfCookie?.sameSite).toBe('Lax');
    }

    const docCookieStr = await page.evaluate(() => document.cookie);
    expect(docCookieStr).toContain('csrf_token=');
    expect(docCookieStr).not.toContain('session_token=');

    // Confirm cookie-authenticated mutation without X-CSRF-Token is strictly rejected (HTTP 403)
    const missingCsrfStatus = await page.evaluate(async () => {
      const r = await fetch('/api/customers', {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: 'No CSRF Probe', email: 'nocsrf@example.com' }),
      });
      await r.text().catch(() => '');
      return r.status;
    });
    expect(missingCsrfStatus).toBe(403);

    await logoutThroughUi(page);
    await page.reload({ waitUntil: 'domcontentloaded' });
    await expect(page.getByPlaceholder('you@company.com')).toHaveValue(user.email);

    // Confirm protected backend route rejects unauthenticated access after logout
    const meRes = await request.get('/api/dashboard/stats');
    expect(meRes.status()).toBe(401);

    // DEF-002: Enforce 5 failed login attempts -> 6th HTTP 429 with Retry-After and safe UI banner (isolated email key)
    const rlEmail = `rl_probe_${uniqueId('d2')}@example.com`;
    await page.getByPlaceholder('you@company.com').fill(rlEmail);
    await page.getByPlaceholder('Enter your password').fill('WrongPass_RL_2026!');
    for (let i = 0; i < 5; i++) {
      const [failRes] = await Promise.all([
        page.waitForResponse((r) => r.url().includes('/api/auth/login') && r.request().method() === 'POST'),
        page.getByRole('button', { name: 'Sign In' }).click(),
      ]);
      expect(failRes.status()).toBe(401);
      await expect(page.getByText('Invalid email or password').first()).toBeVisible();
    }
    const [lockRes] = await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/auth/login') && r.request().method() === 'POST'),
      page.getByRole('button', { name: 'Sign In' }).click(),
    ]);
    expect(lockRes.status()).toBe(429);
    expect(Number(lockRes.headers()['retry-after'] || '0')).toBeGreaterThan(0);
    await expect(page.getByText(/Too many failed login attempts|Too many requests|rate limited/i).first()).toBeVisible();

    runtimeMonitor.assertZeroUnexpectedErrors();
  });

  test('verifies full sidebar navigation, reload persistence, localStorage tampering guard, and multi-tab logout sync', async ({
    page,
    context,
    runtimeMonitor,
  }) => {
    test.setTimeout(60_000);
    await registerAndLoginFreshTenant(page, 'nav');

    const navChecks: Array<[string, string, string]> = [
      ['AI Business Health', 'AI Business Health', '/business-health'],
      ['AI Action Center', 'AI Action Center', '/action-center'],
      ['AI Copilot', 'AI Copilot', '/copilot'],
      ['Sales Analytics', 'Sales Analytics', '/sales'],
      ['Inventory', 'Inventory', '/inventory'],
      ['Customers', 'Customers', '/customers'],
      ['Invoices', 'Invoices', '/invoices'],
      ['Employees', 'Employees', '/employees'],
      ['Profit Analyzer', 'Profit Analyzer', '/profit'],
      ['Reports', 'Reports', '/reports'],
      ['Notifications', 'Notifications', '/notifications'],
      ['Settings', 'Settings', '/settings'],
      ['Profile', 'Profile', '/profile'],
      ['Dashboard', 'Dashboard', '/dashboard'],
    ];

    for (const [label, expectedH1, expectedPath] of navChecks) {
      await navigateSidebar(page, label);
      await expect(page.getByRole('banner').getByRole('heading', { level: 1, name: expectedH1 })).toBeVisible();
      expect(new URL(page.url()).pathname).toBe(expectedPath);
    }

    // Active page & URL route persist across reload
    await navigateSidebar(page, 'Customers');
    await expect(page.getByRole('heading', { level: 1, name: 'Customers' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'All Customers (0)' })).toBeVisible();
    expect(new URL(page.url()).pathname).toBe('/customers');
    await page.reload({ waitUntil: 'networkidle' });
    await expect(page.getByRole('heading', { level: 1, name: 'Customers' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'All Customers (0)' })).toBeVisible();
    expect(new URL(page.url()).pathname).toBe('/customers');

    // Deep link & unknown authenticated route -> 404 Back to Dashboard
    await page.goto('/nonexistent-e2e-route', { waitUntil: 'networkidle' });
    await expect(page.getByRole('heading', { level: 2, name: 'Page Not Found' })).toBeVisible();
    await page.getByRole('button', { name: 'Back to Dashboard' }).click();
    await expect(page.getByRole('banner').getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
    await navigateSidebar(page, 'Customers');
    await expect(page.getByRole('heading', { level: 1, name: 'Customers' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'All Customers (0)' })).toBeVisible();

    // Second tab in same authenticated context loads authenticated state and receives multi-tab logout sync
    const tab2 = await context.newPage();
    await tab2.goto('/', { waitUntil: 'networkidle' });
    await expect(tab2.getByRole('heading', { level: 1, name: 'Customers' })).toBeVisible({ timeout: 10000 });

    await logoutThroughUi(page);
    await expect(tab2.getByRole('heading', { name: 'Welcome back' })).toBeVisible({ timeout: 5000 });
    await tab2.close();

    // LocalStorage spoofing while unauthenticated must NEVER bypass login guard
    await page.evaluate(() => {
      localStorage.setItem('bizops_active_page', 'dashboard');
      localStorage.setItem('bizops_user', JSON.stringify({ id: 1, name: 'Spoofed', email: 'spoof@test.com' }));
    });
    await page.reload({ waitUntil: 'domcontentloaded' });
    await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible();

    runtimeMonitor.assertZeroUnexpectedErrors();
  });

  test('triggers Session Inactivity Warning modal and extends session cleanly via Stay Signed In', async ({
    page,
    runtimeMonitor,
  }) => {
    await registerAndLoginFreshTenant(page, 'sess');

    // Verify real session-status endpoint works first
    const realStatus = await page.evaluate(async () => {
      const r = await fetch('/api/auth/session-status', { credentials: 'include' });
      return { status: r.status, body: await r.json() };
    });
    expect(realStatus.status).toBe(200);
    expect(realStatus.body.authenticated).toBe(true);
    expect(realStatus.body.idle_remaining_seconds).toBeGreaterThan(100);

    // Override client clock + last_interaction in next loaded page OR mock session-status if needed;
    // Wait: let's test POST /api/auth/session-extend directly AND verify InactivityWarningModal UI by advancing Date.now cleanly via addInitScript on reload
    await page.addInitScript(() => {
      const baseNow = Date.now();
      let offset = 0;
      (window as any).__advanceClockMs = (ms: number) => { offset += ms; };
      Date.now = () => baseNow + offset;
    });
    await page.reload({ waitUntil: 'domcontentloaded' });
    await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible({ timeout: 10000 });

    // Advance virtual clock into warning window (1800s idle - 60s remaining = 1740s elapsed)
    await page.evaluate(() => (window as any).__advanceClockMs(1740 * 1000));
    await expect(page.getByText('Session Inactivity Warning')).toBeVisible({ timeout: 5000 });

    const extendPromise = page.waitForResponse((res) =>
      res.url().includes('/api/auth/session-extend') && res.request().method() === 'POST'
    );
    await page.getByRole('button', { name: 'Stay Signed In' }).click();
    const extendRes = await extendPromise;
    expect(extendRes.status()).toBe(200);
    await expect(page.getByText('Session Inactivity Warning')).toBeHidden();

    runtimeMonitor.assertZeroUnexpectedErrors();
  });

  test('enforces dynamic business growth for active tenant while keeping newly registered tenants empty and strictly isolated', async ({
    page,
    runtimeMonitor,
  }) => {
    test.setTimeout(60_000);
    const sharedSku = `SHARED-${uniqueId('ISO').toUpperCase()}`;

    // Tenant A starts clean, creates Customer + Low-Stock Product + Paid Invoice, and sees Dashboard grow dynamically
    await registerAndLoginFreshTenant(page, 'tenanta');

    await navigateSidebar(page, 'Customers');
    await expect(page.getByRole('heading', { name: 'All Customers (0)' })).toBeVisible();
    await page.getByRole('button', { name: 'Add Customer' }).first().click();
    await page.getByPlaceholder('e.g. Selvaraj Annamalai').fill('Tenant A Buyer');
    await page.getByPlaceholder('selvaraj@company.in').fill('buyer@tenanta.example.com');
    await page.getByPlaceholder('Acme Enterprise Pvt. Ltd').fill('Tenant A Holdings');
    await page.getByRole('button', { name: 'Create Customer' }).click();
    await expect(page.getByRole('heading', { name: 'All Customers (1)' })).toBeVisible();

    await navigateSidebar(page, 'Inventory');
    await page.getByRole('button', { name: 'Add Product' }).first().click();
    await page.getByPlaceholder('e.g. Enterprise Suite Pro').fill('Tenant A Shared SKU Item');
    await page.getByPlaceholder('ESP-001').fill(sharedSku);
    await page.locator('div:has(> label:has-text("Current Stock")) input').fill('3');
    await page.locator('div:has(> label:has-text("Reorder Level")) input').fill('10');
    await page.getByPlaceholder('₹3,49,000').fill('₹5,000');
    await page.locator('form button').last().click();
    await expect(page.getByRole('heading', { name: 'Product Inventory (1)' })).toBeVisible();
    await expect(page.locator('tr', { hasText: sharedSku }).getByText(/Low Stock|Critical/)).toBeVisible();

    await navigateSidebar(page, 'Invoices');
    await page.getByRole('button', { name: 'New Invoice' }).first().click();
    await page.locator('form select').nth(1).selectOption('Paid');
    await page.getByPlaceholder('Auto-generated if blank').fill('INV-TENANTA-001');
    await page.getByRole('button', { name: 'Save Invoice & Deduct Stock' }).click();
    await expect(page.getByRole('heading', { name: 'Invoices (1)' })).toBeVisible();

    await navigateSidebar(page, 'Dashboard');
    await expect(page.getByText('No revenue data recorded')).toHaveCount(0);
    await expect(page.getByText('Tenant A Holdings').first()).toBeVisible();

    // Logout Tenant A -> register & login fresh Tenant B -> must start completely empty and allow identical SKU
    await logoutThroughUi(page);
    await registerAndLoginFreshTenant(page, 'tenantb');

    await expect(page.getByText('No revenue data recorded')).toBeVisible();
    await expect(page.getByText('No product sales yet')).toBeVisible();
    await expect(page.getByText('Tenant A Holdings')).toHaveCount(0);

    await navigateSidebar(page, 'Customers');
    await expect(page.getByRole('heading', { name: 'All Customers (0)' })).toBeVisible();
    await navigateSidebar(page, 'Invoices');
    await expect(page.getByRole('heading', { name: 'Invoices (0)' })).toBeVisible();
    await navigateSidebar(page, 'Inventory');
    await expect(page.getByRole('heading', { name: 'Product Inventory (0)' })).toBeVisible();

    // Tenant B creates a product using the exact same SKU without cross-tenant collision
    await page.getByRole('button', { name: 'Add Product' }).first().click();
    await page.getByPlaceholder('e.g. Enterprise Suite Pro').fill('Tenant B Identical SKU');
    await page.getByPlaceholder('ESP-001').fill(sharedSku);
    await page.locator('div:has(> label:has-text("Current Stock")) input').fill('25');
    await page.locator('div:has(> label:has-text("Reorder Level")) input').fill('5');
    await page.getByPlaceholder('₹3,49,000').fill('₹4,000');
    await page.locator('form button').last().click();
    await expect(page.getByRole('heading', { name: 'Product Inventory (1)' })).toBeVisible();
    await expect(page.locator('tr', { hasText: sharedSku }).getByText('In Stock')).toBeVisible();

    runtimeMonitor.assertZeroUnexpectedErrors();
  });

  test('DEF-010: verifies public LandingPage navigation, history Back/Forward, 404 route, and protected route redirect', async ({
    page,
    runtimeMonitor,
  }) => {
    test.setTimeout(60_000);
    const protectedApiHits: string[] = [];
    page.on('request', (req) => {
      const u = req.url();
      if (/\/api\/(customers|inventory|invoices|employees|dashboard|settings)/.test(u)) {
        protectedApiHits.push(u);
      }
    });

    // Unauthenticated root "/" must show LandingPage without calling protected APIs or redirecting to /login
    await page.goto('/', { waitUntil: 'domcontentloaded' });
    await expect(page.getByRole('button', { name: 'Get Started Free' }).first()).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Welcome back' })).toHaveCount(0);
    expect(new URL(page.url()).pathname).toBe('/');
    expect(protectedApiHits).toEqual([]);

    // Anchor navigation & FAQ toggle & interactive Footer modal
    await page.getByRole('link', { name: 'Features' }).first().click();
    await expect(page.getByText('Everything you need to run smarter')).toBeVisible();
    await page.getByRole('button', { name: 'About' }).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);

    const runAndWaitForAuthFetches = async (action: () => Promise<void>) => {
      const inflight = new Set<object>();
      const trackReq = (req: import('@playwright/test').Request) => {
        if (req.url().includes('/api/auth/csrf') || req.url().includes('/health')) {
          inflight.add(req);
        }
      };
      const untrackReq = (req: import('@playwright/test').Request) => {
        inflight.delete(req);
      };
      page.on('request', trackReq);
      page.on('requestfinished', untrackReq);
      page.on('requestfailed', untrackReq);
      try {
        await action();
        await page.waitForTimeout(50);
        await expect.poll(() => inflight.size, { timeout: 5000 }).toBe(0);
      } finally {
        page.off('request', trackReq);
        page.off('requestfinished', untrackReq);
        page.off('requestfailed', untrackReq);
      }
    };

    // Sign In -> /login -> Browser Back -> / -> Browser Forward -> /login
    await runAndWaitForAuthFetches(async () => {
      await page.getByRole('button', { name: 'Sign In', exact: true }).first().click();
      await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible();
      expect(new URL(page.url()).pathname).toBe('/login');
    });
    await page.goBack();
    await expect(page.getByRole('button', { name: 'Get Started Free' }).first()).toBeVisible();
    expect(new URL(page.url()).pathname).toBe('/');
    await runAndWaitForAuthFetches(async () => {
      await page.goForward();
      await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible();
      expect(new URL(page.url()).pathname).toBe('/login');
    });

    // Unknown unauthenticated route displays 404 Back to Home / Sign In
    await page.goto('/nonexistent-public-page', { waitUntil: 'domcontentloaded' });
    await expect(page.getByRole('heading', { level: 2, name: 'Page Not Found' })).toBeVisible();
    await page.getByRole('button', { name: 'Back to Home' }).click();
    await expect(page.getByRole('button', { name: 'Get Started Free' }).first()).toBeVisible();

    // Register a clean user, then verify unauthenticated /customers triggers guard & restores destination after login
    const u = makeTestUser('def010');
    await signUpThroughUi(page, u);
    await page.goto('/customers', { waitUntil: 'domcontentloaded' });
    await expect(page.getByText('Please sign in to access your dashboard.')).toBeVisible();
    expect(protectedApiHits).toEqual([]);

    await page.getByPlaceholder('you@company.com').fill(u.email);
    await page.getByPlaceholder('Enter your password').fill(u.password);
    await page.getByRole('button', { name: 'Sign In' }).click();
    await expect(page.getByRole('banner').getByRole('heading', { level: 1, name: 'Customers' })).toBeVisible({ timeout: 10000 });
    expect(new URL(page.url()).pathname).toBe('/customers');

    runtimeMonitor.assertZeroUnexpectedErrors();
  });
});
