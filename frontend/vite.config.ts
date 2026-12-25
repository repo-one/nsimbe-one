import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// NSIMBE_API_URL and NSIMBE_DEV_PORT let the Playwright suite run a second dev server against its own backend.
declare const process: { env: Record<string, string | undefined> } // Node global; @types/node is not a dependency
const apiUrl = process.env.NSIMBE_API_URL ?? 'http://127.0.0.1:8000'
const devPort = process.env.NSIMBE_DEV_PORT ? Number(process.env.NSIMBE_DEV_PORT) : 5173

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: devPort,
    proxy: {
      '/api': apiUrl,
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}', 'tests/unit/**/*.test.{ts,tsx}'],
    css: false,
    // Heavy form tests (many fields, user-event typing) exceed 5 s when 19 jsdom workers share the machine.
    testTimeout: 20000,
    hookTimeout: 20000,
  },
})
