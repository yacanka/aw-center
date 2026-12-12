import { fileURLToPath, URL } from 'node:url'

import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import { certificatePdfAssets } from './scripts/certificate-pdf-assets'

// https://vitejs.dev/config/
export default defineConfig(({ mode }) => {
  loadEnv(mode, process.cwd(), '')

  return {
    // Let jsdom supply per-window storage even when Node exposes its own storage globals.
    test: { execArgv: ['--no-experimental-webstorage'] },
    plugins: [
      vue(),
      certificatePdfAssets(),
      {
        name: 'django-preview-paths',
        configurePreviewServer(server) {
          server.middlewares.use((request, _response, next) => {
            // Django serves the SPA/PWA at /app/ and compiled assets at /core/.
            // Preview's base middleware otherwise rejects the canonical /app/ URLs.
            if (request.url?.startsWith('/app/')) {
              request.url = `${server.config.base.replace(/\/$/, '')}${request.url}`
            }
            next()
          })
        }
      }
    ],
    define:
      mode === 'test'
        ? {
            'import.meta.env.VITE_API_URL': JSON.stringify('/')
          }
        : undefined,
    base: mode == 'development' ? './' : '/core/',
    server: process.env.AWCENTER_VITE_RELOAD === '0' ? { hmr: false, watch: null } : {},
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url))
      }
    },
    build: {
      outDir: 'dist',
      assetsDir: 'assets'
    }
  }
})
