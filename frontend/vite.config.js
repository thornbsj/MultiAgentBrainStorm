import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    }
  },
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8001',
        changeOrigin: true
      },
      '/static': {
        target: 'http://127.0.0.1:8001',
        changeOrigin: true
      },
      '/ws': {
        target: 'ws://127.0.0.1:8001',
        ws: true
      }
    },
    hmr: {
      path: '__vite_hmr'
    },
    allowedHosts: true,
  }
})
