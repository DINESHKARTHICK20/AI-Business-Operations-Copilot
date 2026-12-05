import { defineConfig, type Plugin } from 'vite';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const rootDir = path.resolve(__dirname, '../..');

const dbMode = (process.env.PLAYWRIGHT_DB_MODE || 'sqlite').toLowerCase();
const frontendPort = Number(
  process.env.PLAYWRIGHT_FRONTEND_PORT || (dbMode === 'mysql' ? '5180' : '5179')
);
const backendPort = Number(
  process.env.PLAYWRIGHT_BACKEND_PORT || (dbMode === 'mysql' ? '8102' : '8101')
);
const backendOrigin = `http://127.0.0.1:${backendPort}`;

if (frontendPort === 5173 || backendPort === 8000) {
  throw new Error(
    `[playwright-vite] Refusing to bind active dev ports (frontend=${frontendPort}, backend=${backendPort}). ` +
      'Isolated Playwright tests must run on dedicated non-production ports.'
  );
}

function figmaAssetResolver(): Plugin {
  return {
    name: 'figma-asset-resolver',
    resolveId(id: string) {
      if (id.startsWith('figma:asset/')) {
        const filename = id.replace('figma:asset/', '');
        return path.resolve(rootDir, 'src/assets', filename);
      }
      return undefined;
    },
  };
}

export default defineConfig({
  root: rootDir,
  cacheDir: path.resolve(rootDir, 'node_modules/.vite-playwright'),
  plugins: [figmaAssetResolver(), react(), tailwindcss()],
  resolve: {
    alias: {
      '@': path.resolve(rootDir, './src'),
    },
  },
  optimizeDeps: {
    entries: ['index.html', 'src/main.tsx'],
  },
  server: {
    host: '127.0.0.1',
    port: frontendPort,
    strictPort: true,
    watch: {
      ignored: [
        '**/.venv*/**',
        '**/backups/**',
        '**/test-results/**',
        '**/playwright-report/**',
        '**/dist/**',
        '**/scripts/**',
        '**/alembic/**',
      ],
    },
    warmup: {
      clientFiles: ['./index.html', './src/main.tsx'],
    },
    headers: {
      'Content-Security-Policy':
        `default-src 'self'; script-src 'self' 'unsafe-inline' 'unsafe-eval'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data: blob:; connect-src 'self' ws://localhost:${frontendPort} ws://127.0.0.1:${frontendPort} http://localhost:${frontendPort} http://127.0.0.1:${frontendPort} http://localhost:${backendPort} http://127.0.0.1:${backendPort}; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self';`,
      'X-Content-Type-Options': 'nosniff',
      'X-Frame-Options': 'DENY',
      'Referrer-Policy': 'strict-origin-when-cross-origin',
      'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=()',
    },
    proxy: {
      '/api': {
        target: backendOrigin,
        changeOrigin: true,
        configure: (proxy) => {
          proxy.on('proxyReq', (proxyReq, req) => {
            const socketIp = req.socket?.remoteAddress || '127.0.0.1';
            proxyReq.setHeader('x-forwarded-for', socketIp);
            proxyReq.setHeader('x-forwarded-proto', 'http');
            proxyReq.setHeader('x-forwarded-host', req.headers.host || `127.0.0.1:${frontendPort}`);
          });
        },
      },
      '/health': {
        target: backendOrigin,
        changeOrigin: true,
        configure: (proxy) => {
          proxy.on('proxyReq', (proxyReq, req) => {
            const socketIp = req.socket?.remoteAddress || '127.0.0.1';
            proxyReq.setHeader('x-forwarded-for', socketIp);
          });
        },
      },
      '/docs': {
        target: backendOrigin,
        changeOrigin: true,
      },
      '/redoc': {
        target: backendOrigin,
        changeOrigin: true,
      },
      '/openapi.json': {
        target: backendOrigin,
        changeOrigin: true,
      },
    },
  },
  base: '/',
  assetsInclude: ['**/*.svg', '**/*.csv'],
});
