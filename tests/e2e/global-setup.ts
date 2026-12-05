import fs from 'node:fs';
import path from 'node:path';
import type { FullConfig } from '@playwright/test';

interface IsolationManifest {
  isolated: boolean;
  dbMode: string;
  dbEngine: string;
  useMysql: boolean;
  disableDotenv: boolean;
  databaseName?: string;
  hasLegacyPasswordCol: boolean;
  dbRelativePath: string;
  backendPort: number;
  frontendPort: number;
  startedAt: string;
}

export default async function globalSetup(config: FullConfig): Promise<void> {
  const rootDir = process.cwd();
  const expectedMode = (process.env.PLAYWRIGHT_DB_MODE || 'sqlite').toLowerCase();
  const defaultPort = expectedMode === 'mysql' ? '5180' : '5179';
  const baseURL = config.projects[0]?.use?.baseURL || `http://127.0.0.1:${defaultPort}`;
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
  const manifestMode = (manifest.dbMode || (manifest.useMysql ? 'mysql' : 'sqlite')).toLowerCase();
  const commonInvalid =
    manifest.isolated !== true ||
    manifest.disableDotenv !== true ||
    manifest.hasLegacyPasswordCol !== false ||
    manifest.backendPort === 8000 ||
    manifest.frontendPort === 5173 ||
    manifestMode !== expectedMode ||
    manifest.dbRelativePath.includes('bizops_staging');

  const sqliteInvalid =
    expectedMode === 'sqlite' &&
    (manifest.useMysql !== false ||
      manifest.dbEngine !== 'sqlite' ||
      !manifest.dbRelativePath.startsWith('test-results/') ||
      manifest.dbRelativePath.includes('backend/'));

  const mysqlInvalid =
    expectedMode === 'mysql' &&
    (manifest.useMysql !== true ||
      manifest.dbEngine !== 'mysql' ||
      manifest.databaseName !== 'bizops_test');

  if (commonInvalid || sqliteInvalid || mysqlInvalid) {
    throw new Error(
      `DB ISOLATION GUARD: Invalid isolation manifest detected for mode='${expectedMode}': ${JSON.stringify(manifest)}`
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
