import fs from 'node:fs';
import path from 'node:path';
import type { FullConfig } from '@playwright/test';

interface IsolationManifest {
  isolated: boolean;
  dbEngine: string;
  useMysql: boolean;
  disableDotenv: boolean;
  hasLegacyPasswordCol: boolean;
  dbRelativePath: string;
  backendPort: number;
  frontendPort: number;
  startedAt: string;
}

export default async function globalSetup(config: FullConfig): Promise<void> {
  const rootDir = process.cwd();
  const baseURL = config.projects[0]?.use?.baseURL || 'http://127.0.0.1:5179';
  const parsedUrl = new URL(baseURL);

  if (parsedUrl.port === '5173' && process.env.PLAYWRIGHT_ALLOW_LIVE_READONLY !== '1') {
    throw new Error(
      'DB ISOLATION GUARD: Refusing to target live port 5173 without explicit read-only opt-in.'
    );
  }

  const manifestPath = path.join(
    rootDir,
    'test-results',
    '.isolated-db',
    'isolation-manifest.json'
  );
  if (!fs.existsSync(manifestPath)) {
    throw new Error(
      `DB ISOLATION GUARD: Missing isolation manifest at ${manifestPath}. Isolated test server did not initialize.`
    );
  }

  const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8')) as IsolationManifest;
  if (
    manifest.isolated !== true ||
    manifest.useMysql !== false ||
    manifest.disableDotenv !== true ||
    manifest.dbEngine !== 'sqlite' ||
    manifest.hasLegacyPasswordCol !== false ||
    manifest.backendPort === 8000 ||
    manifest.frontendPort === 5173 ||
    !manifest.dbRelativePath.startsWith('test-results/') ||
    manifest.dbRelativePath.includes('backend/') ||
    manifest.dbRelativePath.includes('bizops_staging')
  ) {
    throw new Error(
      `DB ISOLATION GUARD: Invalid isolation manifest detected: ${JSON.stringify(manifest)}`
    );
  }

  const healthRes = await fetch(`${baseURL}/health`);
  if (!healthRes.ok) {
    throw new Error(`Health endpoint preflight failed: HTTP ${healthRes.status}`);
  }
  const health = (await healthRes.json()) as { status?: string; database?: string };
  if (health.status !== 'healthy' || health.database !== 'connected') {
    throw new Error(`Unexpected health payload before tests: ${JSON.stringify(health)}`);
  }
}
