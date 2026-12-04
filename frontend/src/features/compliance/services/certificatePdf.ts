import { getDocument, GlobalWorkerOptions } from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?worker&url'

declare const __PDF_ASSETS_DEV_PATH__: string

GlobalWorkerOptions.workerSrc = workerUrl

export function openCertificatePdf(data: Uint8Array) {
  const assetDirectory = new URL('.', new URL(workerUrl, document.baseURI)).href
  const resourceUrl = (folder: string) =>
    __PDF_ASSETS_DEV_PATH__
      ? new URL(`${__PDF_ASSETS_DEV_PATH__}${folder}/`, document.baseURI).href
      : assetDirectory

  return getDocument({
    data,
    cMapUrl: resourceUrl('cmaps'),
    standardFontDataUrl: resourceUrl('standard_fonts'),
    wasmUrl: resourceUrl('wasm'),
    useWasm: false,
    disableWorkerRendering: true,
    canvasMaxAreaInBytes: 16_000_000
  })
}
