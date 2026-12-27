<template>
  <n-flex class="app-page-container">
    <n-card title="PDF Splitter">
      <n-grid responsive="self" item-responsive cols="12" x-gap="12" y-gap="18">
        <n-grid-item span="12">
          <n-upload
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
import { computed, ref, onBeforeUnmount } from 'vue'
import { getFileNameAndExt } from '@/shared/utils/text'
import { selectedUploadFile } from '@/shared/utils/uploads'
import { UploadFileInfo } from 'naive-ui'
import { notifyError } from '@/shared/services/notify'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { splitPdfArchive, type PdfSplitParameters } from '@/features/tools/api/pdfTools'
import { saveBlobAsFile } from '@/shared/services/download'

const splitter = ref<PdfSplitParameters>({
  parts: null,
  pages_per_parts: null
})

const mode = ref<keyof PdfSplitParameters>('parts')
const modes = [
  { label: 'Number of parts', value: 'parts' },
  { label: 'Maximum pages per part', value: 'pages_per_parts' }
]
const modeLabel = computed(() => modes.find((item) => item.value === mode.value)!.label)
const file = computed(() => selectedUploadFile(fileList.value, false))
const fileError = computed(() =>
  file.value && (!/\.pdf$/i.test(file.value.name) || !file.value.size)
    ? 'Select a non-empty PDF.'
    : ''
)
const ready = computed(
  () => !submitting.value && file.value && !fileError.value && (splitter.value[mode.value] ?? 0) > 0
)
let disposed = false
onBeforeUnmount(() => {
  disposed = true
})
const submitting = ref(false)

const fileList = ref<UploadFileInfo[]>([])

function handleFileChange(options: { fileList: UploadFileInfo[] }) {
  fileList.value = options.fileList
}

async function splitPdf() {
  const selectedFile = selectedUploadFile(fileList.value)
  if (!selectedFile || !ready.value) return
  submitting.value = true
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
    notifyError(formatApiErrorFeedback(error), 'Error while uploading file', 0)
    window.$loadingBar.error()
  } finally {
    submitting.value = false
  }
}
</script>
