import { spawn } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const rootDir = path.resolve(__dirname, '..');

const args = process.argv.slice(2);
const cliBin = path.join(rootDir, 'node_modules', '@playwright', 'test', 'cli.js');

for (const key of ['DATABASE_URL', 'MYSQL_URL', 'MYSQL_DATABASE_URL', 'DB_PATH']) {
  const val = String(process.env[key] || '').trim().toLowerCase();
  if (val && (val.includes('bizops_staging') || val.includes('root:') || val.includes('bizops_app:'))) {
    console.error(`ISOLATION ABORT: Refusing unsafe ambient ${key} override.`);
    process.exit(1);
  }
}

const childEnv = {
  ...process.env,
  PLAYWRIGHT_DB_MODE: 'mysql',
  PLAYWRIGHT_FRONTEND_PORT: process.env.PLAYWRIGHT_FRONTEND_PORT || '5180',
  PLAYWRIGHT_BACKEND_PORT: process.env.PLAYWRIGHT_BACKEND_PORT || '8102',
  PLAYWRIGHT_OUTPUT_DIR: process.env.PLAYWRIGHT_OUTPUT_DIR || 'test-results/run-mysql',
};

const child = spawn(process.execPath, [cliBin, 'test', ...args], {
  cwd: rootDir,
  env: childEnv,
  stdio: 'inherit',
});

child.on('exit', (code, signal) => {
  if (signal) process.exit(1);
  process.exit(code ?? 1);
});
