import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  globalSetup: "./lib/global-setup.ts",
  timeout: 120_000,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["json", { outputFile: "out/test-results.json" }]],
  use: {
    baseURL: process.env.FRONTEND_URL || "http://localhost:3000",
    browserName: "chromium",
    trace: "off",
  },
});
