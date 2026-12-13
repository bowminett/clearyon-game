import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // In dev, forward /api to the FastAPI server so the browser sees one origin.
    proxy: { '/api': 'http://localhost:8000' },
  },
  test: { environment: 'node' },
})
