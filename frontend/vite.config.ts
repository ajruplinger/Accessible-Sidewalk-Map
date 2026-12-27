import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

/** Configure Vite to build the React app and serve it during development. */
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": "http://localhost:8000" },
  },
  test: {
    environment: "jsdom",
    setupFiles: "./src/__tests__/setup.ts",
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
