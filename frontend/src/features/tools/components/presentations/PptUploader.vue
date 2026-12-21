<script setup lang="ts">
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { ref } from 'vue'
import { formatApiError } from '@/shared/api/apiError'
import { usePresentationController } from '@/features/tools/composables/presentationController'
import {
  useMessage,
  NUpload,
  NUploadDragger,
  NIcon,
  NInput,
  UploadCustomRequestOptions
} from 'naive-ui'
import { CloudArrowUp24Regular as UploadIcon } from '@vicons/fluent'
import type { Job } from '@/features/jobs/api/jobs'

const msg = useMessage()
const title = ref('')
const controller = usePresentationController()
const upload = useIdempotentAction()

async function handleUploadReq({ file, onFinish, onError }: UploadCustomRequestOptions) {
  if (!file.file) return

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
    msg.error(formatApiError(cause))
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
      directory-dnd
      :custom-request="handleUploadReq"
      :show-file-list="false"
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
    <n-text depth="3"
      >Slides render in the background. You can leave this page after the upload.</n-text
    >
  </n-space>
</template>
