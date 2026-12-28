<script setup lang="ts">
import { showErrorMessage } from '@/shared/services/notify'
import { errorText } from '@/shared/api/errorLanguage'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { ref } from 'vue'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { usePresentationController } from '@/features/tools/composables/presentationController'
import {
  useMessage,
  NUpload,
  NUploadDragger,
  NIcon,
  NInput,
  NButton,
  type UploadFileInfo,
  type UploadCustomRequestOptions
} from 'naive-ui'
import { CloudArrowUp24Regular as UploadIcon } from '@vicons/fluent'
import type { Job } from '@/features/jobs/api/jobs'

const msg = useMessage()
const title = ref('')
const uploader = ref<import('naive-ui').UploadInst>()
const selected = ref<UploadFileInfo>()
const generatedTitle = ref('')
const busy = ref(false)
function stage({ fileList }: { fileList: UploadFileInfo[] }) {
  const item = fileList[0]
  selected.value = undefined
  if (item && (!item.file?.size || !/\.pptx$/i.test(item.name))) {
    msg.error(errorText('Select a non-empty PPTX file.', 'Boş olmayan bir PPTX dosyası seçin.'))
    return
  }
  selected.value = item
  const next = item?.name.replace(/\.pptx$/i, '').slice(0, 255) ?? ''
  if (title.value === generatedTitle.value || !title.value) title.value = next
  generatedTitle.value = next
}
const controller = usePresentationController()
const upload = useIdempotentAction()

async function handleUploadReq({ file, onFinish, onError }: UploadCustomRequestOptions) {
  if (!file.file || busy.value) return
  busy.value = true

  const form = new FormData()
  const fingerprint = title.value.trim() || file.name.replace(/\.pptx?$/i, '')
  form.append('title', fingerprint)
  form.append('file', file.file)

  window.$loadingBar.start()
  try {
    const job = await upload.run(
      fingerprint,
      (key) => controller.uploadPresentation(form, key),
      file.file
    )
    onFinish()
    window.$loadingBar.finish()
    msg.success('Presentation conversion queued.')
    emit('queued', job)
  } catch (cause) {
    onError()
    window.$loadingBar.error()
    showErrorMessage(formatApiErrorFeedback(cause), msg)
  } finally {
    busy.value = false
  }
}

const emit = defineEmits<{ queued: [job: Job] }>()
</script>

<template>
  <n-space vertical>
    <n-form-item label="Presentation title (optional)">
      <n-input v-model:value="title" placeholder="Defaults to the file name" :maxlength="255" />
    </n-form-item>
    <n-upload
      ref="uploader"
      :max="1"
      :default-upload="false"
      @change="stage"
      :custom-request="handleUploadReq"
      :show-file-list="true"
      accept=".pptx"
      :disabled="controller.loading.value"
    >
      <n-upload-dragger>
        <div>
          <n-icon size="48">
            <UploadIcon />
          </n-icon>
          <div v-if="controller.loading.value">
            Please wait while the conversion job is queued...
          </div>
          <div v-else>Choose a PPTX file or drop it here</div>
        </div>
      </n-upload-dragger>
    </n-upload>
    <n-button
      type="primary"
      :disabled="!selected || busy"
      :loading="busy"
      @click="uploader?.submit(selected?.id)"
      >Upload and convert</n-button
    >
    <n-text depth="3"
      >Slides render in the background. You can leave this page after the upload.</n-text
    >
  </n-space>
</template>
