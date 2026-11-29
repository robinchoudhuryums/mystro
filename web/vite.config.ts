import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// In development the page is served by Vite and the API by `masterbench app --no-build`.
const API = process.env.MASTERBENCH_API ?? 'http://127.0.0.1:7861'

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': API } },
  test: { environment: 'jsdom', restoreMocks: true },
})
