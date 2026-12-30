import { mkdir, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { resolve } from 'node:path'
import { build } from 'vite'
import vue from '@vitejs/plugin-vue'

const root = fileURLToPath(new URL('../', import.meta.url))
async function render() {
  const result = await build({
    root,
    configFile: false,
    publicDir: false,
    envDir: false,
    plugins: [vue()],
    logLevel: 'warn',
    resolve: { alias: { '@': resolve(root, 'src') } },
    build: {
      write: false,
      cssCodeSplit: false,
      modulePreload: false,
      assetsInlineLimit: () => true,
      rolldownOptions: {
        input: resolve(root, 'src/dashboardHtml/main.ts'),
        output: { format: 'iife', codeSplitting: false }
      }
    }
  })
  if (Array.isArray(result) || !('output' in result)) throw new Error('Unexpected build output.')
  const script = result.output.find((file) => file.type === 'chunk')
  const css = result.output.find((file) => file.type === 'asset' && file.fileName.endsWith('.css'))
  if (
    !script ||
    css?.type !== 'asset' ||
    result.output.length !== 2 ||
    script.imports.length ||
    script.dynamicImports.length
  )
    throw new Error('The dashboard must be self-contained.')
  // Django replaces this marker inside the escaped srcdoc, once per authorized export.
  const payload = '__AW_DASHBOARD_SNAPSHOT_V1__'
  const head =
    '<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Certification Dashboard</title>'
  const inner =
    '<!doctype html><html lang="tr"><head>' +
    head +
    '<style>' +
    css.source +
    '</style></head><body><div id="app"></div>' +
    '<script type="application/json" id="snapshot">' +
    payload +
    '</script>' +
    '<script>' +
    script.code.replace(/<\/script/gi, '<\\/script') +
    '</script></body></html>'
  const srcdoc = inner
    .replaceAll('&', '&amp;')
    .replaceAll('"', '&quot;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
  return (
    '<!doctype html><html lang="tr"><head>' +
    head +
    '</head><body style="margin:0">\n' +
    '<iframe title="Certification Dashboard" sandbox="allow-scripts allow-downloads" style="display:block;width:100%;height:100vh;height:100dvh;border:0" srcdoc="' +
    srcdoc +
    '"></iframe>\n</body></html>'
  )
}

const output = resolve(root, 'dist')
await mkdir(output, { recursive: true })
await writeFile(resolve(output, 'certification-dashboard.template.html'), await render())
