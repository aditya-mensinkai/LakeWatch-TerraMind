import { defineConfig, devices } from '@playwright/test'

/**
 * The suite runs against a FRESH production build on its own port, so a stale
 * preview server can never make a passing test lie. The same static build is
 * what ships; there is no dev-only behaviour under test.
 *
 * WebGL is enabled in headless chromium through SwiftShader so the MapLibre and
 * three.js paths are exercised rather than skipped.
 */
const PORT = 4174

export default defineConfig({
  testDir: './tests',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 20_000 },
  reporter: [['list']],
  use: {
    baseURL: `http://localhost:${PORT}`,
    trace: 'off',
    video: 'off',
    screenshot: 'only-on-failure',
    launchOptions: {
      args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'],
    },
  },
  projects: [
    {
      name: 'desktop-1920',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1920, height: 1080 } },
    },
  ],
  webServer: {
    command: `npx vite build --outDir dist-test --emptyOutDir && npx vite preview --outDir dist-test --port ${PORT} --strictPort`,
    url: `http://localhost:${PORT}`,
    reuseExistingServer: false,
    timeout: 240_000,
    stdout: 'ignore',
    stderr: 'pipe',
  },
})