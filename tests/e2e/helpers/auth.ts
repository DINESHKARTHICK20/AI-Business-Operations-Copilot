import zlib from 'node:zlib';
import { expect, type Page } from '@playwright/test';

export function extractPdfStreamsText(pdfBuf: Buffer): string {
  const raw = pdfBuf.toString('latin1');
  const chunks: string[] = [raw];
  const regex = /stream\r?\n([\s\S]*?)\r?\nendstream/g;
  let match: RegExpExecArray | null;
  while ((match = regex.exec(raw)) !== null) {
    const streamBytes = Buffer.from(match[1], 'latin1');
    try {
      chunks.push(zlib.inflateSync(streamBytes).toString('utf8'));
    } catch {
      // Non-flate stream
    }
  }
  const joined = chunks.join('\n');
  const hexDecoded: string[] = [];
  const hexRe = /<([0-9A-Fa-f]{4,})>/g;
  let hm: RegExpExecArray | null;
  while ((hm = hexRe.exec(joined)) !== null) {
    if (hm[1].length % 2 === 0) {
      hexDecoded.push(Buffer.from(hm[1], 'hex').toString('utf8'));
    }
  }
  return joined + '\n' + hexDecoded.join('\n');
}

export interface RegisteredUser {
  name: string;
  company: string;
  bizType: string;
  email: string;
  password: string;
}

export function uniqueId(prefix: string): string {
  const rand = Math.random().toString(36).slice(2, 8);
  return `${prefix}_${Date.now()}_${rand}`;
}

export function makeTestUser(tag: string, overrides?: Partial<RegisteredUser>): RegisteredUser {
  const emailId = uniqueId(tag).toLowerCase();
  const pwSalt = Math.random().toString(36).slice(2, 10).toUpperCase();
  return {
    name: `QA ${tag} User`,
    company: `QA ${tag} Corp`,
    bizType: 'SaaS',
    email: `${emailId}@example.com`,
    password: `CopilotSecret_${pwSalt}_2026!`,
    ...overrides,
  };
}

export async function signUpThroughUi(page: Page, user: RegisteredUser): Promise<void> {
  const onSignUp = await page.getByRole('heading', { name: 'Create your account' }).isVisible().catch(() => false);
  if (!onSignUp) {
    const alreadyOnLogin = await page.getByRole('heading', { name: 'Welcome back' }).isVisible().catch(() => false);
    if (!alreadyOnLogin) {
      await page.goto('/', { waitUntil: 'domcontentloaded' });
      const signInBtn = page.getByRole('button', { name: 'Sign In', exact: true }).first();
      const loginHeading = page.getByRole('heading', { name: 'Welcome back' });
      await expect(signInBtn.or(loginHeading)).toBeVisible({ timeout: 10000 });
      if (await signInBtn.isVisible().catch(() => false)) {
        await signInBtn.click();
      }
    }
    await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible();
    await page.getByRole('button', { name: 'Create Account' }).click();
  }
  await expect(page.getByRole('heading', { name: 'Create your account' })).toBeVisible();

  await page.getByPlaceholder('Enter your full name').fill(user.name);
  await page.getByPlaceholder('Your company name').fill(user.company);
  await page.locator('select').selectOption(user.bizType);
  await page.getByPlaceholder('you@company.com').fill(user.email);
  await page.getByPlaceholder('Min. 12 characters').fill(user.password);
  await page.getByPlaceholder('Repeat password').fill(user.password);
  await page.locator('#agree').check();

  const submitBtn = page.getByRole('button', { name: 'Create Account' });
  await expect(submitBtn).toBeEnabled();
  await submitBtn.click();

  await expect(page.getByText('Account created successfully. Redirecting to sign in...')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible({ timeout: 10000 });
}

export async function loginThroughUi(
  page: Page,
  email: string,
  password: string,
  options?: { rememberMe?: boolean }
): Promise<void> {
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible();
  await page.getByPlaceholder('you@company.com').fill(email);
  await page.getByPlaceholder('Enter your password').fill(password);

  if (options?.rememberMe) {
    await page.locator('#remember').check();
  }

  await page.getByRole('button', { name: 'Sign In' }).click();
  await expect(page.locator('aside').getByText(email).or(page.getByRole('heading', { level: 1, name: 'Dashboard' }))).toBeVisible({ timeout: 10000 });
}

export async function getCsrfCookieFromRequest(page: Page): Promise<string> {
  const res = await page.request.get('/api/auth/csrf');
  const data = (await res.json().catch(() => ({}))) as { csrf_token?: string };
  return data.csrf_token || '';
}

export async function registerAndLoginFreshTenant(page: Page, tag: string): Promise<RegisteredUser> {
  const user = makeTestUser(tag);
  await signUpThroughUi(page, user);
  await loginThroughUi(page, user.email, user.password);
  await expect(page.getByRole('banner').getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
  return user;
}

export async function navigateSidebar(page: Page, label: string): Promise<void> {
  const sidebarBtn = page.locator('aside button').filter({ hasText: label }).first();
  await sidebarBtn.click();
}

export async function logoutThroughUi(page: Page): Promise<void> {
  const healthWait = page
    .waitForResponse((r) => r.url().includes('/health'), { timeout: 5000 })
    .catch(() => null);
  const csrfWait = page
    .waitForResponse((r) => r.url().includes('/api/auth/csrf'), { timeout: 5000 })
    .catch(() => null);
  await navigateSidebar(page, 'Logout');
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible();
  await Promise.all([healthWait, csrfWait]);
}
