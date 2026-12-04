import { readFileSync, readdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import type { Plugin } from 'vite'

const pdfPackage = fileURLToPath(new URL('../node_modules/pdfjs-dist/', import.meta.url))
const resources = {
  cmaps: /\.bcmap$|^LICENSE$/,
  standard_fonts: /\.(pfb|ttf)$|^LICENSE_/,
  wasm: /_nowasm_fallback\.js$|^LICENSE_(?:PDFJS_)?(?:JBIG2|OPENJPEG)$/
}

export function certificatePdfAssets(): Plugin {
  return {
    name: 'certificate-pdf-assets',
    config(_config, { command }) {
      const developmentPath = `/@fs/${pdfPackage.replaceAll('\\', '/')}`
      return {
        define: {
          __PDF_ASSETS_DEV_PATH__: JSON.stringify(command === 'serve' ? developmentPath : '')
        }
      }
    },
    generateBundle() {
      this.emitFile({
        type: 'asset',
        fileName: 'assets/pdfjs-LICENSE.txt',
        source: readFileSync(`${pdfPackage}LICENSE`)
      })
      for (const [folder, include] of Object.entries(resources)) {
        for (const file of readdirSync(`${pdfPackage}${folder}`).filter((name) =>
          include.test(name)
        )) {
          const assetName = file.startsWith('LICENSE') ? `pdfjs-${folder}-${file}.txt` : file
          // Both the offline PWA manifest and the desktop server consume a flat asset directory.
          this.emitFile({
            type: 'asset',
            fileName: `assets/${assetName}`,
            source: readFileSync(`${pdfPackage}${folder}/${file}`)
          })
        }
      }
    }
  }
}
