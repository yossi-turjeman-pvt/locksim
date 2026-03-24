import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/mgmt': 'http://localhost:3001',
      '/smartlock': 'http://localhost:3001',
      '/oauth': 'http://localhost:3001',
      '/health': 'http://localhost:3001',
    }
  }
})
