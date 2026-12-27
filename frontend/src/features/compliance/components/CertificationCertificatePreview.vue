<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowDownload24Regular } from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import type { PDFDocumentLoadingTask, PDFDocumentProxy } from 'pdfjs-dist'
import { errorFeedback, formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { saveBlobAsFile } from '@/shared/services/download'

const props = defineProps<{
  project?: string
  loadCertificate: (project: string, signal: AbortSignal) => Promise<Blob>
}>()
const emit = defineEmits<{ close: [] }>()

const theme = useThemeVars()
const loading = ref(false)
const errorMessage = ref<ErrorFeedback>('')
const canvas = ref<HTMLCanvasElement | null>(null)
const certificate = ref<Blob>()
const pageCount = ref(0)
const pageNumber = ref(0)
const rendered = ref(false)
let controller: AbortController | undefined
let loadingTask: PDFDocumentLoadingTask | undefined
let pdf: PDFDocumentProxy | undefined

function resetPreview() {
  controller?.abort()
  controller = undefined
  void loadingTask?.destroy().catch(() => undefined)
  loadingTask = undefined
  pdf = undefined
  loading.value = false
  errorMessage.value = ''
  certificate.value = undefined
  pageCount.value = 0
  pageNumber.value = 0
  rendered.value = false
}

watch(
  () => props.project,
  (project) => {
    resetPreview()
    if (project) void openPreview(project)
  },
  { immediate: true }
)
onBeforeUnmount(resetPreview)

async function openPreview(project: string) {
  const request = new AbortController()
  controller = request
  loading.value = true

  let file: Blob
  try {
    file = await props.loadCertificate(project, request.signal)
  } catch (error) {
    if (!request.signal.aborted) {
      errorMessage.value = formatApiErrorFeedback(error)
      loading.value = false
    }
    return
  }
  if (request.signal.aborted) return
  certificate.value = file

  try {
    const { openCertificatePdf } = await import('../services/certificatePdf')
    const data = new Uint8Array(await file.arrayBuffer())
    if (request.signal.aborted) return
    loadingTask = openCertificatePdf(data)
    const document = await loadingTask.promise
    if (request.signal.aborted) return
    pdf = document
    pageCount.value = document.numPages
    await renderPage(1)
  } catch (error) {
    if (!request.signal.aborted) {
      const cause = error instanceof Error ? error.name : ''
      if (cause === 'PasswordException') {
        errorMessage.value = errorFeedback(
          'Tip sertifikası PDF dosyası parola gerektiriyor.',
          'İndir düğmesiyle dosyayı kaydedin. Yetkiniz varsa PDF okuyucunuzda parolayla açın.'
        )
      } else if (cause === 'InvalidPDFException' || !file.size) {
        errorMessage.value = errorFeedback(
          file.size
            ? 'Tip sertifikası geçerli bir PDF olarak okunamadı.'
            : 'Tip sertifikası dosyası boş.',
          'Proje yöneticisinden sertifikanın açılabilen bir PDF kopyasını yüklemesini isteyin.'
        )
      } else {
        errorMessage.value = errorFeedback(
          'Tip sertifikasının PDF önizlemesi başlatılamadı.',
          'İndir düğmesiyle sertifikayı kaydedip PDF okuyucunuzda açın. Dosya orada da açılmıyorsa proje yöneticisine bildirin.'
        )
      }
      loading.value = false
    }
  }
}

async function renderPage(number: number) {
  const signal = controller?.signal
  if (!pdf || !signal || signal.aborted) return
  loading.value = true
  rendered.value = false
  errorMessage.value = ''
  pageNumber.value = number
  try {
    const page = await pdf.getPage(number)
    await nextTick()
    if (signal.aborted || !canvas.value) return
    const surface = canvas.value
    const size = page.getViewport({ scale: 1 })
    const viewport = page.getViewport({
      scale: Math.min(2, 2000 / Math.max(size.width, size.height))
    })
    surface.width = Math.ceil(viewport.width)
    surface.height = Math.ceil(viewport.height)
    await page.render({ canvas: surface, viewport, background: 'white' }).promise
    page.cleanup()
    if (!signal.aborted) rendered.value = true
  } catch {
    if (!signal.aborted)
      errorMessage.value = errorFeedback(
        `Sertifikanın ${number}. sayfası görüntülenemedi.`,
        'Başka bir sayfayı deneyin veya İndir düğmesiyle dosyayı kaydedip bu sayfayı PDF okuyucunuzda açın.'
      )
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

function downloadCertificate() {
  if (certificate.value && props.project) {
    saveBlobAsFile(certificate.value, `${props.project}-tc-certificate.pdf`)
  }
}
</script>

<template>
  <n-modal
    :show="!!project"
    preset="card"
    title="Tip sertifikası"
    aria-label="Tip sertifikası"
    class="certificate-preview"
    @update:show="emit('close')"
  >
    <n-flex v-if="certificate" align="center" justify="space-between" class="preview-actions">
      <n-flex v-if="pageCount > 1" align="center" :size="8">
        <n-button
          size="small"
          :disabled="loading || pageNumber <= 1"
          @click="renderPage(pageNumber - 1)"
        >
          Önceki sayfa
        </n-button>
        <span aria-live="polite">{{ pageNumber }} / {{ pageCount }}</span>
        <n-button
          size="small"
          :disabled="loading || pageNumber >= pageCount"
          @click="renderPage(pageNumber + 1)"
        >
          Sonraki sayfa
        </n-button>
      </n-flex>
      <n-button class="preview-download" secondary @click="downloadCertificate">
        <template #icon><ArrowDownload24Regular aria-hidden="true" /></template>
        İndir
      </n-button>
    </n-flex>
    <div v-if="loading" class="preview-loading" role="status">
      <n-spin size="small" /> Önizleme yükleniyor…
    </div>
    <n-alert v-if="errorMessage" type="error" role="alert"
      ><ErrorMessage :message="errorMessage"
    /></n-alert>
    <div
      v-show="rendered"
      class="preview-page"
      role="region"
      aria-label="Sertifika önizlemesi"
      tabindex="0"
    >
      <canvas ref="canvas" role="img" :aria-label="`Tip sertifikası sayfa ${pageNumber}`" />
    </div>
  </n-modal>
</template>

<style scoped>
:global(.certificate-preview) {
  width: min(56rem, calc(100% - 24px));
}
.preview-actions {
  margin-block-end: 12px;
}
.preview-download {
  margin-inline-start: auto;
}
.preview-loading {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 8px;
  min-height: 120px;
}
.preview-page {
  max-height: 68dvh;
  overflow: auto;
  background: v-bind('theme.bodyColor');
  border: 1px solid v-bind('theme.borderColor');
}
.preview-page:focus-visible {
  outline: 2px solid v-bind('theme.primaryColor');
  outline-offset: 2px;
}
.preview-page canvas {
  display: block;
  max-width: 100%;
  height: auto;
  margin-inline: auto;
}
@media (max-width: 640px) {
  .preview-actions button {
    min-height: 44px;
    padding-inline: 10px;
  }
}
</style>
