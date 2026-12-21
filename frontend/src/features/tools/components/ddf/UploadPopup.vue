<template>
  <n-modal
    v-model:show="showModal"
    preset="dialog"
    title="Upload Word"
    :mask-closable="!store.saving"
    :closable="!store.saving"
    :close-on-esc="!store.saving"
    centered
    class="app-modal app-modal--small"
  >
    <div class="modal-content">
      <n-upload
        ref="upload"
        :disabled="store.saving"
        directory-dnd
        :show-file-list="false"
        :max="1"
        accept=".docm,.docx"
        :custom-request="handleUploadReq"
      >
        <n-upload-dragger>
          <n-text style="font-size: 16px"> Click or drag a file to this area to upload </n-text>
          <n-p depth="3" style="margin: 8px 0 0 0"> Upload DDF Word file </n-p>
        </n-upload-dragger>
      </n-upload>
    </div>
  </n-modal>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { NModal, type UploadInst, type UploadCustomRequestOptions } from 'naive-ui'
import { useDdfController } from '@/features/tools/composables/ddfController'

const showModal = ref(false)
const upload = ref<UploadInst>()
const store = useDdfController()

function setActive(show: boolean) {
  showModal.value = show
}

defineExpose({
  setActive
})

async function handleUploadReq({ file, onFinish, onError }: UploadCustomRequestOptions) {
  if (!file.file) {
    onError()
    upload.value?.clear()
    return
  }
  const formData = new FormData()
  formData.append('file', file.file)
  window.$loadingBar.start()
  const result = await store.uploadDdf(formData)
  if (result.ok) {
    onFinish()
    window.$loadingBar.finish()
    setActive(false)
  } else {
    onError()
    window.$loadingBar.error()
  }
  upload.value?.clear()
}
</script>

<style scoped></style>
