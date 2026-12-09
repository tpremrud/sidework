import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  timeout: 35_000,
  outputDir: process.env.UI_EVIDENCE ? `${process.env.UI_EVIDENCE}/raw` : "test-results",
  reporter: process.env.UI_EVIDENCE
    ? [["list"], ["json", { outputFile: `${process.env.UI_EVIDENCE}/results.json` }]]
    : "list",
  use: {
    browserName: "chromium",
    channel: process.env.UI_BROWSER_CHANNEL || undefined,
    trace: "retain-on-failure",
  },
});
