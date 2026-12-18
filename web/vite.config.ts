import react from '@vitejs/plugin-react'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'

export default defineConfig(({ mode }) => {
  const target = loadEnv(mode, import.meta.dirname, 'API_').API_TARGET || 'http://localhost:8000'
  return {
    plugins: [react()],
    worker: { format: 'es' as const },
    server: {
      // 瀏覽器只看到同一個網域，所以後端不用開 CORS。正式環境由 Caddyfile 做同樣的轉送。
      proxy: {
        '/api': { target, changeOrigin: true, rewrite: (path: string) => path.replace(/^\/api/, '') },
      },
    },
    test: { environment: 'jsdom', setupFiles: ['src/test/setup.ts'] },
  }
})
