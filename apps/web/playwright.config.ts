import { defineConfig } from '@playwright/test';
export default defineConfig({ testDir: './e2e', use: { baseURL: process.env.SAATH_TEST_URL || 'http://127.0.0.1:8000', channel: 'chrome', headless: true }, workers: 1 });
