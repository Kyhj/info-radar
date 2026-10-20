import { defineConfig } from "@playwright/test";

// SUT 链路（细化 §5）：本文件只管起 vite（:5173 → proxy → web:8000）；
// docker compose up -d（web/db/es）是运行前置，不在此管。
export default defineConfig({
  testDir: "./e2e",
  use: {
    baseURL: "http://127.0.0.1:5173",
  },
  webServer: {
    command: "pnpm dev",
    url: "http://127.0.0.1:5173",
    reuseExistingServer: true,
    timeout: 30_000,
  },
});
