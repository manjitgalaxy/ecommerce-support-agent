import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In development the React app runs on http://localhost:5173 and forwards every
// /api request to the Python API (support-agent-api) on port 8000.
// Change the target if you start the API on another port.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
