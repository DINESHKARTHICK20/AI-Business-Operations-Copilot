import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { test as base, expect, type ConsoleMessage, type Request, type Response } from '@playwright/test';

export interface CapturedConsoleError {
  type: string;
  text: string;
  locationUrl?: string;
}

export interface CapturedNetworkFailure {
  kind: 'requestfailed' | 'http_error';
  url: string;
  method: string;
  status?: number;
  errorText?: string;
}

export interface AppRuntimeMonitor {
  consoleErrors: CapturedConsoleError[];
  pageErrors: string[];
  networkFailures: CapturedNetworkFailure[];
  allowExpectedUnauthorized(urlPattern: RegExp | string): void;
  allowExpectedHttpError(urlPattern: RegExp | string, statuses?: number[]): void;
  allowExpectedConsolePattern(pattern: RegExp | string): void;
  assertZeroUnexpectedErrors(): void;
}

function matchesPattern(value: string, patterns: Array<RegExp | string>): boolean {
  return patterns.some((pattern) =>
    typeof pattern === 'string' ? value.includes(pattern) : pattern.test(value)
  );
}

function findVenvPython(rootDir: string): string {
  const candidates = [
    path.join(rootDir, '.venv', 'Scripts', 'python.exe'),
    path.join(rootDir, '.venv', 'bin', 'python'),
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) return candidate;
  }
  return process.platform === 'win32' ? 'python' : 'python3';
}

export const test = base.extend<
  { runtimeMonitor: AppRuntimeMonitor },
  { _projectRateLimitIsolation: void }
>({
  _projectRateLimitIsolation: [
    async ({}, use, workerInfo) => {
      // Clear ONLY the isolated test rate_limits bucket once per independent browser project worker
      // so multi-browser runs (chromium -> firefox -> webkit) do not hit cumulative 127.0.0.1 signup quotas
      // while preserving 100% active rate-limiting enforcement inside each browser suite.
      const dbMode = (process.env.PLAYWRIGHT_DB_MODE || 'sqlite').toLowerCase();
      if (process.env.PLAYWRIGHT_ALLOW_LIVE_READONLY !== '1') {
        const rootDir = process.cwd();
        const py = findVenvPython(rootDir);
        const args = [
          path.join(rootDir, 'scripts', 'isolated_test_env.py'),
          '--reset-test-rate-limits',
          '--mode',
          dbMode === 'mysql' ? 'mysql' : 'sqlite',
        ];
        if (dbMode !== 'mysql' && process.env.PLAYWRIGHT_DB_PATH) {
          args.push('--db-path', process.env.PLAYWRIGHT_DB_PATH);
        }
        execFileSync(py, args, {
          cwd: rootDir,
          env: process.env,
          stdio: 'pipe',
          timeout: 20000,
        });
      }
      void workerInfo;
      await use();
    },
    { scope: 'worker', auto: true },
  ],

  runtimeMonitor: async ({ page }, use, testInfo) => {
    const consoleErrors: CapturedConsoleError[] = [];
    const pageErrors: string[] = [];
    const networkFailures: CapturedNetworkFailure[] = [];

    // Initial unauthenticated SPA load checks GET /api/auth/me which legitimately returns HTTP 401.
    const allowed401Urls: Array<RegExp | string> = [/\/api\/auth\/me(?:\?.*)?$/];
    const allowedHttpErrors: Array<{ pattern: RegExp | string; statuses?: number[] }> = [];
    const allowedConsolePatterns: Array<RegExp | string> = [];
    let sawAllowed401 = false;

    const onConsole = (msg: ConsoleMessage) => {
      if (msg.type() !== 'error') return;
      consoleErrors.push({
        type: msg.type(),
        text: msg.text(),
        locationUrl: msg.location()?.url,
      });
    };

    const onPageError = (err: Error) => {
      pageErrors.push(err.message || String(err));
    };

    const onRequestFailed = (req: Request) => {
      const url = req.url();
      const errText = req.failure()?.errorText || 'unknown network failure';
      // Chromium (net::ERR_ABORTED), Firefox (NS_BINDING_ABORTED), and WebKit (Load request cancelled) cancel external Google Fonts fetches on mid-flight page.reload().
      if (
        (errText === 'net::ERR_ABORTED' || errText === 'NS_BINDING_ABORTED' || errText === 'Load request cancelled') &&
        (url.includes('fonts.gstatic.com') || url.includes('fonts.googleapis.com'))
      ) {
        return;
      }
      networkFailures.push({
        kind: 'requestfailed',
        url,
        method: req.method(),
        errorText: errText,
      });
    };

    const onResponse = (res: Response) => {
      const status = res.status();
      if (status < 400) return;
      if (status === 401 && matchesPattern(res.url(), allowed401Urls)) {
        sawAllowed401 = true;
        return;
      }
      const allowedMatch = allowedHttpErrors.some((rule) => {
        const urlOk = typeof rule.pattern === 'string'
          ? res.url().includes(rule.pattern)
          : rule.pattern.test(res.url());
        const statusOk = !rule.statuses || rule.statuses.includes(status);
        return urlOk && statusOk;
      });
      if (allowedMatch) {
        return;
      }
      networkFailures.push({
        kind: 'http_error',
        url: res.url(),
        method: res.request().method(),
        status,
      });
    };

    page.on('console', onConsole);
    page.on('pageerror', onPageError);
    page.on('requestfailed', onRequestFailed);
    page.on('response', onResponse);

    const monitor: AppRuntimeMonitor = {
      consoleErrors,
      pageErrors,
      networkFailures,
      allowExpectedUnauthorized(urlPattern: RegExp | string) {
        allowed401Urls.push(urlPattern);
      },
      allowExpectedHttpError(urlPattern: RegExp | string, statuses?: number[]) {
        allowedHttpErrors.push({ pattern: urlPattern, statuses });
      },
      allowExpectedConsolePattern(pattern: RegExp | string) {
        allowedConsolePatterns.push(pattern);
      },
      assertZeroUnexpectedErrors() {
        const unexpectedConsole = consoleErrors.filter((entry) => {
          if (matchesPattern(entry.text, allowedConsolePatterns)) return false;
          // Firefox logs aborted external Google Fonts downloads on mid-flight page.reload() as NS_BINDING_ABORTED (2152398850).
          if (
            entry.text.includes('downloadable font: download failed') &&
            entry.text.includes('status=2152398850') &&
            (entry.text.includes('fonts.gstatic.com') || entry.text.includes('fonts.googleapis.com'))
          ) {
            return false;
          }
          // Chromium logs "Failed to load resource: ... 401 (Unauthorized)" for expected /api/auth/me check.
          if (
            sawAllowed401 &&
            entry.text.includes('401') &&
            entry.locationUrl &&
            matchesPattern(entry.locationUrl, allowed401Urls)
          ) {
            return false;
          }
          return true;
        });

        expect(pageErrors, `Uncaught page errors detected: ${JSON.stringify(pageErrors)}`).toEqual([]);
        expect(
          unexpectedConsole,
          `Unexpected browser console errors detected: ${JSON.stringify(unexpectedConsole)}`
        ).toEqual([]);
        expect(
          networkFailures,
          `Failed network requests detected: ${JSON.stringify(networkFailures)}`
        ).toEqual([]);
      },
    };

    await use(monitor);

    try {
      if (testInfo.status === 'passed') {
        monitor.assertZeroUnexpectedErrors();
      }
    } finally {
      if (consoleErrors.length || pageErrors.length || networkFailures.length) {
        await testInfo.attach('runtime-diagnostics.json', {
          body: Buffer.from(
            JSON.stringify({ consoleErrors, pageErrors, networkFailures }, null, 2),
            'utf8'
          ),
          contentType: 'application/json',
        });
      }
      page.off('console', onConsole);
      page.off('pageerror', onPageError);
      page.off('requestfailed', onRequestFailed);
      page.off('response', onResponse);
    }
  },
});

export { expect };
