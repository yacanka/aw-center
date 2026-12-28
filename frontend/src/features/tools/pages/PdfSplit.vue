<template>
  <n-flex class="app-page-container">
    <n-card title="PDF Splitter">
      <n-grid responsive="self" item-responsive cols="12" x-gap="12" y-gap="18">
        <n-grid-item span="12">
          <n-upload
            ref="upload"
            :file-list="fileList"
            :max="1"
            accept=".pdf"
            @change="handleFileChange"
            :disabled="submitting"
            :default-upload="false"
          >
            <n-upload-dragger>
              <n-text style="font-size: 16px"> Click or drag a file to this area to upload </n-text>
              <n-p depth="3" style="margin: 8px 0 0 0">
                Pages are balanced across parts. A maximum of 4 pages per part splits a 10-page
                document into 4, 3 and 3 pages.
              </n-p>
            </n-upload-dragger>
          </n-upload>
        </n-grid-item>
        <n-gi span="0:12 640:5">
          <n-select
            v-model:value="mode"
            :options="modes"
            aria-label="Split by"
            :disabled="submitting"
          />
        </n-gi>
        <n-gi span="0:12 640:4">
          <n-input-number
            ref="quantity"
            :key="mode"
            v-model:value="splitter[mode]"
            :min="1"
            :precision="0"
            :placeholder="modeLabel"
            :aria-label="modeLabel"
            :disabled="submitting"
            style="width: 100%"
          />
        </n-gi>
        <n-gi span="0:12 640:3">
          <n-button block type="primary" :loading="submitting" :disabled="!ready" @click="splitPdf">
            Split and download
          </n-button>
        </n-gi>
        <n-gi span="12">
          <RecoveryAlert
            v-if="failure"
            :message="failure"
            :code="failureCode"
            :action-label="
              replaceFile ? errorText('Choose a different PDF', 'Farklı PDF seç') : undefined
            "
            @action="choosePdf"
          />
          <n-text role="status" :type="fileError ? 'error' : 'default'">{{
            fileError ||
            (!file
              ? 'Select a PDF to begin.'
              : !splitter[mode]
                ? 'Enter ' + modeLabel.toLowerCase() + '.'
                : '')
          }}</n-text>
        </n-gi>
      </n-grid>
    </n-card>
  </n-flex>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, onBeforeUnmount, watch } from 'vue'
import { getFileNameAndExt } from '@/shared/utils/text'
import { selectedUploadFile } from '@/shared/utils/uploads'
import type { InputNumberInst, UploadFileInfo, UploadInst } from 'naive-ui'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { formatApiErrorFeedback, getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'
import { splitPdfArchive, type PdfSplitParameters } from '@/features/tools/api/pdfTools'
import { saveBlobAsFile } from '@/shared/services/download'

const splitter = ref<PdfSplitParameters>({
  parts: null,
  pages_per_parts: null
})

const mode = ref<keyof PdfSplitParameters>('parts')
const upload = ref<UploadInst>()
const quantity = ref<InputNumberInst>()
const failure = ref<ErrorFeedback>('')
const failureCode = ref('')
const replaceFile = computed(() =>
  ['PDF_ENCRYPTED', 'PDF_EMPTY', 'PDF_INVALID'].includes(failureCode.value)
)
const parameterHint = computed(() =>
  errorText(
    'Enter a positive whole number. The PDF can be split into up to 1,000 parts.',
    'Pozitif bir tam sayı girin. PDF en fazla 1.000 parçaya bölünebilir.'
  )
)
const modes = [
  { label: 'Number of parts', value: 'parts' },
  { label: 'Maximum pages per part', value: 'pages_per_parts' }
]
const modeLabel = computed(() => modes.find((item) => item.value === mode.value)!.label)
const fileList = ref<UploadFileInfo[]>([])
const file = computed(() => selectedUploadFile(fileList.value, false))
const fileError = computed(() => {
  if (file.value && (!/\.pdf$/i.test(file.value.name) || !file.value.size))
    return errorText('Select a non-empty PDF.', 'Boş olmayan bir PDF seçin.')
  const value = splitter.value[mode.value]
  if (
    value !== null &&
    (!Number.isInteger(value) || value < 1 || (mode.value === 'parts' && value > 1000))
  )
    return parameterHint.value
  return ''
})
watch([file, mode, () => splitter.value[mode.value]], () => {
  failure.value = ''
  failureCode.value = ''
})

async function choosePdf() {
  fileList.value = []
  await nextTick()
  upload.value?.openOpenFileDialog()
}
const ready = computed(
  () => !submitting.value && file.value && !fileError.value && (splitter.value[mode.value] ?? 0) > 0
)
let disposed = false
onBeforeUnmount(() => {
  disposed = true
})
const submitting = ref(false)

function handleFileChange(options: { fileList: UploadFileInfo[] }) {
  fileList.value = options.fileList
}

async function splitPdf() {
  const selectedFile = selectedUploadFile(fileList.value)
  if (!selectedFile || !ready.value) return
  submitting.value = true
  failure.value = ''
  window.$loadingBar.start()
  try {
    const { name } = getFileNameAndExt(fileList.value[0].name)
    const output = await splitPdfArchive(selectedFile, {
      parts: null,
      pages_per_parts: null,
      [mode.value]: splitter.value[mode.value]
    })
    window.$loadingBar.finish()
    if (disposed) return
    saveBlobAsFile(output, `${name || 'Split'}.zip`)
    window.$notification.success({
      title: 'Success',
      description: 'Split completed',
      duration: 3000
    })
  } catch (error) {
    window.$loadingBar.error()
    if (disposed) return
    failureCode.value = getApiErrorCode(error) ?? ''
    if (failureCode.value === 'PDF_SPLIT_PARAMETERS_INVALID') {
      failure.value = parameterHint.value
    } else failure.value = formatApiErrorFeedback(error)
  } finally {
    submitting.value = false
    if (!disposed && failureCode.value === 'PDF_SPLIT_PARAMETERS_INVALID')
      void nextTick(() => quantity.value?.focus())
  }
}
</script>
