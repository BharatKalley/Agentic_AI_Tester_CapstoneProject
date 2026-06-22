import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './generated_tests',
  timeout: 30_000,
  fullyParallel: false,
  reporter: [['html'], ['json', { outputFile: 'execution/playwright_results.json' }]],
  use: {
    baseURL: process.env.BASE_URL || 'https://the-internet.herokuapp.com',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
  ],
});
