import { defineConfig } from '@playwright/test'
import { P } from './data'

export default defineConfig({
  testMatch: 'regression.spec.ts',
  workers: 1, retries: 0, timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: process.argv.includes('--list') ? 'list' : [['list'], ['./reporter.cjs']],
  use: {
    baseURL: 'https://garbagego.anjyue.com/',
    browserName: 'chromium', locale: 'zh-TW', timezoneId: 'Asia/Taipei',
    viewport: { width: 1440, height: 960 },
    geolocation: { latitude: P.lat, longitude: P.lon },
    serviceWorkers: 'block', screenshot: 'only-on-failure',
    launchOptions: { args: ['--enable-unsafe-swiftshader'] },
  },
})
