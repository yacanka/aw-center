import { readdirSync } from 'node:fs'
import { fileURLToPath, URL } from 'node:url'

import { defineConfig } from 'vite'
import { version } from './package.json'
import vue from '@vitejs/plugin-vue'
import { certificatePdfAssets } from './scripts/certificate-pdf-assets'

// https://vitejs.dev/config/
export default defineConfig(({ mode }) => {
  return {
    // Let jsdom supply per-window storage even when Node exposes its own storage globals.
    test: {
      include: ['tests/unit/**/*.test.ts', 'tests/contracts/**/*.test.mjs'],
      execArgv: ['--no-experimental-webstorage']
    },
    plugins: [
      vue(),
      certificatePdfAssets(),
      {
        name: 'project-artwork-index',
        generateBundle() {
          const directory = new URL('./src/features/compliance/assets/aircraft/', import.meta.url)
          const keys = readdirSync(directory)
            .filter((name) => name.endsWith('.webp'))
            .sort()
            .map((name) => name.slice(0, -5))
          this.emitFile({ type: 'asset', fileName: 'project-artwork.txt', source: keys.join('\n') })
        }
      },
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
    define: {
      'import.meta.env.APP_VERSION': JSON.stringify(version),
      'import.meta.env.VITE_API_URL': JSON.stringify(
        mode === 'development' ? process.env.VITE_API_URL || '/' : '/'
      )
    },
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
