<template>
  <n-modal
    v-model:show="showModal"
    preset="dialog"
    title="Import DDF"
    :mask-closable="!store.saving"
    :closable="!store.saving"
    :close-on-esc="!store.saving"
    centered
    class="app-modal app-modal--small"
  >
    <div class="modal-content">
      <n-upload
        v-model:file-list="files"
        :disabled="store.saving"
        :default-upload="false"
        :max="1"
        accept=".docm,.docx"
      >
        <n-upload-dragger>
          <n-text>Choose or drop a DDF Word file (.docx, .docm)</n-text>
        </n-upload-dragger>
      </n-upload>
      <n-alert v-if="files.length && !validFile" type="error" role="alert">
        Select a non-empty .docx or .docm file.
      </n-alert>
      <n-p>Uploading creates a new DDF record.</n-p>
    </div>
    <template #action>
      <n-button
        type="primary"
        :loading="store.saving"
        :disabled="!validFile || store.saving"
        @click="uploadAndSave"
      >
        Upload and save
      </n-button>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { NModal, type UploadFileInfo } from 'naive-ui'
import { selectedUploadFile } from '@/shared/utils/uploads'
import { useDdfController } from '@/features/tools/composables/ddfController'
import type { IDdf } from '@/features/tools/models/ddf'

const emit = defineEmits<{ saved: [record: IDdf] }>()
const showModal = ref(false)
const files = ref<UploadFileInfo[]>([])
const validFile = computed(() => {
  const file = selectedUploadFile(files.value, false)
  return file?.size && /\.doc[xm]$/i.test(file.name) ? file : null
})
const store = useDdfController()

function setActive(show: boolean) {
  files.value = []
  showModal.value = show
}

defineExpose({
  setActive
})

async function uploadAndSave() {
  if (!validFile.value || store.saving) return
  const formData = new FormData()
  formData.append('file', validFile.value)
  const result = await store.uploadDdf(formData)
  if (result.ok) {
    setActive(false)
    emit('saved', result.data)
  }
}
</script>
