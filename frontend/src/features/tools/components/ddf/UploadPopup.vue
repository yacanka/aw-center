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
        ref="upload"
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
        {{
          errorText(
            'Select a non-empty .docx or .docm file.',
            'Boş olmayan bir .docx veya .docm dosyası seçin.'
          )
        }}
      </n-alert>
      <RecoveryAlert
        v-if="failure"
        :message="failure"
        code="DDF_IMPORT_INVALID"
        :action-label="errorText('Choose corrected DOCX', 'Düzeltilmiş DOCX’i seç')"
        @action="replaceDocument"
      />
      <n-p>Uploading creates a new DDF record.</n-p>
    </div>
    <template #action>
      <n-button
        type="primary"
        :loading="store.saving"
        :disabled="!validFile || store.saving || !!failure"
        @click="uploadAndSave"
      >
        Upload and save
      </n-button>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import { computed, ref, nextTick, watch } from 'vue'
import { NModal, type UploadFileInfo, type UploadInst } from 'naive-ui'
import { errorText } from '@/shared/api/errorLanguage'
import type { ErrorFeedback } from '@/shared/api/apiError'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { selectedUploadFile } from '@/shared/utils/uploads'
import { useDdfController } from '@/features/tools/composables/ddfController'
import type { IDdf } from '@/features/tools/models/ddf'

const emit = defineEmits<{ saved: [record: IDdf] }>()
const showModal = ref(false)
const files = ref<UploadFileInfo[]>([])
const failure = ref<ErrorFeedback>('')
const upload = ref<UploadInst>()
watch(files, () => {
  failure.value = ''
})
async function replaceDocument() {
  files.value = []
  await nextTick()
  upload.value?.openOpenFileDialog()
}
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
  if (!validFile.value || store.saving || failure.value) return
  const formData = new FormData()
  formData.append('file', validFile.value)
  const result = await store.uploadDdf(formData)
  if (result.ok) {
    setActive(false)
    emit('saved', result.data)
  } else failure.value = result.feedback ?? ''
}
</script>
