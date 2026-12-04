import crypto from 'node:crypto';
import { spawn, execFileSync, execSync } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const rootDir = path.resolve(__dirname, '../..');

const FRONTEND_PORT = Number(process.env.PLAYWRIGHT_FRONTEND_PORT || '5179');
const BACKEND_PORT = Number(process.env.PLAYWRIGHT_BACKEND_PORT || '8101');
const ISOLATED_DB_DIR = path.join(rootDir, 'test-results', '.isolated-db');
const DEFAULT_ISOLATED_DB = path.join(ISOLATED_DB_DIR, 'playwright_e2e_test.db');
const ISOLATED_DB_PATH = path.resolve(process.env.PLAYWRIGHT_DB_PATH || DEFAULT_ISOLATED_DB);
const MANIFEST_PATH = path.join(ISOLATED_DB_DIR, 'isolation-manifest.json');
const VITE_TEST_CONFIG = path.join(rootDir, 'tests', 'e2e', 'vite.test.config.ts');

function assertStrictIsolationConfig() {
  if (FRONTEND_PORT === 5173 || BACKEND_PORT === 8000) {
    throw new Error(
      `ISOLATION VIOLATION: Refusing active ports (frontend=${FRONTEND_PORT}, backend=${BACKEND_PORT}).`
    );
  }

  const forbiddenActiveDb = path.resolve(rootDir, 'backend', 'ai_bizops.db').toLowerCase();
  const resolvedLower = ISOLATED_DB_PATH.toLowerCase();
  const isolatedRootLower = path.resolve(rootDir, 'test-results').toLowerCase();

  if (resolvedLower === forbiddenActiveDb) {
    throw new Error(`ISOLATION VIOLATION: Refusing active SQLite DB (${ISOLATED_DB_PATH}).`);
  }
  if (!resolvedLower.startsWith(isolatedRootLower + path.sep)) {
    throw new Error(
      `ISOLATION VIOLATION: PLAYWRIGHT_DB_PATH must reside inside test-results/ (got ${ISOLATED_DB_PATH}).`
    );
  }
  if (resolvedLower.includes('bizops_staging')) {
    throw new Error(`ISOLATION VIOLATION: Refusing staging DB identifier in ${ISOLATED_DB_PATH}.`);
  }
}

function findPython() {
  const candidates = [
    path.join(rootDir, '.venv', 'Scripts', 'python.exe'),
    path.join(rootDir, '.venv', 'bin', 'python'),
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) return candidate;
  }
  return process.platform === 'win32' ? 'python' : 'python3';
}

function killPid(pid) {
  if (!pid || pid <= 4) return;
  try {
    if (process.platform === 'win32') {
      execSync(`taskkill /F /T /PID ${pid}`, { stdio: 'ignore' });
    } else {
      process.kill(pid, 'SIGKILL');
    }
  } catch {
    // Process already exited.
  }
}

function httpHealthOk(url) {
  return new Promise((resolve) => {
    const req = http.get(url, { timeout: 1500 }, (res) => {
      let body = '';
      res.on('data', (chunk) => {
        body += chunk;
      });
      res.on('end', () => {
        if (res.statusCode !== 200) return resolve(false);
        try {
          const parsed = JSON.parse(body);
          return resolve(parsed?.status === 'healthy' && parsed?.database === 'connected');
        } catch {
          return resolve(false);
        }
      });
    });
    req.on('error', () => resolve(false));
    req.on('timeout', () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function waitForHealth(url, timeoutMs = 45000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (await httpHealthOk(url)) return true;
    await new Promise((r) => setTimeout(r, 400));
  }
  return false;
}

function createIsolatedBackendEnv() {
  return {
    ...process.env,
    BIZOPS_DISABLE_DOTENV: '1',
    ENVIRONMENT: 'development',
    USE_MYSQL: 'false',
    DB_BACKEND: 'sqlite',
    DATABASE_URL: '',
    MYSQL_URL: '',
    MYSQL_DATABASE_URL: '',
    DB_PATH: ISOLATED_DB_PATH,
    SECRET_KEY: crypto.randomBytes(48).toString('base64url'),
    RATE_LIMIT_SALT: crypto.randomBytes(48).toString('base64url'),
    ADMIN_API_KEY: crypto.randomBytes(48).toString('base64url'),
    SECRET_KEY_PREVIOUS: '',
    CORS_ALLOWED_ORIGINS: `http://127.0.0.1:${FRONTEND_PORT},http://localhost:${FRONTEND_PORT}`,
    PLAYWRIGHT_FRONTEND_PORT: String(FRONTEND_PORT),
    PLAYWRIGHT_BACKEND_PORT: String(BACKEND_PORT),
  };
}

function prepareIsolatedDatabase(pythonBin, env) {
  fs.mkdirSync(ISOLATED_DB_DIR, { recursive: true });
  if (process.env.PLAYWRIGHT_FRESH_DB !== '0') {
    for (const suffix of ['', '-wal', '-shm', '-journal']) {
      const target = `${ISOLATED_DB_PATH}${suffix}`;
      if (fs.existsSync(target)) fs.rmSync(target, { force: true });
    }
  }

  const initScript = [
    'import json',
    'import backend.database as db',
    'from backend.models import User, LegacyOrphansArchive, RateLimit, ConcurrencyLease',
    'assert not db.is_mysql_mode(), "ISOLATION ERROR: MySQL mode must be disabled"',
    'assert db.mysql_engine is None, "ISOLATION ERROR: mysql_engine must not be initialized"',
    'model_cols = [c.name for c in User.__table__.columns]',
    'assert "password" not in model_cols, f"SCHEMA ERROR: legacy password column in ORM: {model_cols}"',
    'db.Base.metadata.create_all(bind=db.engine, tables=[LegacyOrphansArchive.__table__, RateLimit.__table__, ConcurrencyLease.__table__])',
    'print(json.dumps({"ok": True, "sqlite_path": str(db.SQLITE_PATH), "has_legacy_password_col": ("password" in model_cols)}))',
  ].join('\n');

  const out = execFileSync(pythonBin, ['-c', initScript], {
    cwd: rootDir,
    env,
    encoding: 'utf8',
    timeout: 30000,
  });

  const lastLine = out.trim().split(/\r?\n/).pop() || '{}';
  const parsed = JSON.parse(lastLine);
  if (!parsed.ok || path.resolve(parsed.sqlite_path).toLowerCase() !== ISOLATED_DB_PATH.toLowerCase()) {
    throw new Error(`Isolated SQLite bootstrap mismatch: ${lastLine}`);
  }

  const manifest = {
    isolated: true,
    dbEngine: 'sqlite',
    useMysql: false,
    disableDotenv: true,
    hasLegacyPasswordCol: Boolean(parsed.has_legacy_password_col),
    dbRelativePath: path.relative(rootDir, ISOLATED_DB_PATH).replaceAll('\\', '/'),
    backendPort: BACKEND_PORT,
    frontendPort: FRONTEND_PORT,
    startedAt: new Date().toISOString(),
  };
  fs.writeFileSync(MANIFEST_PATH, JSON.stringify(manifest, null, 2) + '\n', 'utf8');
  return manifest;
}

let backendProc = null;
let viteProc = null;
let exiting = false;

function shutdown() {
  if (exiting) return;
  exiting = true;
  if (viteProc?.pid) killPid(viteProc.pid);
  if (backendProc?.pid) killPid(backendProc.pid);
  process.exit(0);
}

process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
process.on('exit', shutdown);

async function main() {
  assertStrictIsolationConfig();
  const pythonBin = findPython();
  const isolatedEnv = createIsolatedBackendEnv();
  const manifest = prepareIsolatedDatabase(pythonBin, isolatedEnv);
  console.log(
    `[playwright-server] Isolated SQLite DB initialized (${manifest.dbRelativePath}, backend=${BACKEND_PORT}, frontend=${FRONTEND_PORT})`
  );

  backendProc = spawn(
    pythonBin,
    ['-u', '-m', 'uvicorn', 'main:app', '--host', '127.0.0.1', '--port', String(BACKEND_PORT)],
    {
      cwd: rootDir,
      env: isolatedEnv,
      stdio: ['ignore', 'pipe', 'pipe'],
      windowsHide: true,
    }
  );
  backendProc.stdout.on('data', (chunk) => process.stdout.write(`[pw-backend] ${chunk}`));
  backendProc.stderr.on('data', (chunk) => process.stderr.write(`[pw-backend] ${chunk}`));
  backendProc.on('exit', (code) => {
    if (!exiting && code !== 0) {
      console.error(`[playwright-server] Isolated backend exited with code ${code}`);
      shutdown();
    }
  });

  const backendReady = await waitForHealth(`http://127.0.0.1:${BACKEND_PORT}/health`, 90000);
  if (!backendReady) {
    throw new Error(`Isolated FastAPI backend did not become healthy on port ${BACKEND_PORT}.`);
  }

  const viteBin = path.join(rootDir, 'node_modules', 'vite', 'bin', 'vite.js');
  viteProc = spawn(process.execPath, [viteBin, '--config', VITE_TEST_CONFIG], {
    cwd: rootDir,
    env: isolatedEnv,
    stdio: ['ignore', 'pipe', 'pipe'],
    windowsHide: true,
  });
  viteProc.stdout.on('data', (chunk) => process.stdout.write(`[pw-vite] ${chunk}`));
  viteProc.stderr.on('data', (chunk) => process.stderr.write(`[pw-vite] ${chunk}`));
  viteProc.on('exit', (code) => {
    if (!exiting && code !== 0) {
      console.error(`[playwright-server] Isolated Vite exited with code ${code}`);
      shutdown();
    }
  });

  const proxyReady = await waitForHealth(`http://127.0.0.1:${FRONTEND_PORT}/health`, 30000);
  if (!proxyReady) {
    throw new Error(`Isolated Vite frontend/proxy did not become healthy on port ${FRONTEND_PORT}.`);
  }

  // Warm up index.html & entry transforms once before Playwright opens tests.
  try {
    const warmRes = await fetch(`http://127.0.0.1:${FRONTEND_PORT}/`, {
      signal: AbortSignal.timeout(20000),
    });
    await warmRes.text();
  } catch {
    // Non-fatal; browser smoke test still validates live rendering.
  }

  console.log(`[playwright-server] Isolated test app ready at http://127.0.0.1:${FRONTEND_PORT}/`);
}

main().catch((err) => {
  console.error('[playwright-server] Fatal startup error:', err);
  if (viteProc?.pid) killPid(viteProc.pid);
  if (backendProc?.pid) killPid(backendProc.pid);
  process.exit(1);
});
