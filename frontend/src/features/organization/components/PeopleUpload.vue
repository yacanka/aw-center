<template>
  <n-modal
    v-model:show="showModal"
    preset="dialog"
    title="Import shared people directory"
    centered
    class="app-modal app-modal--small"
  >
    <div class="modal-content">
      <n-upload
        directory-dnd
        :show-file-list="false"
        :max="1"
        accept=".xlsm,.xlsx"
        :custom-request="handleUploadReq"
      >
        <n-upload-dragger>
          <n-text style="font-size: 16px"> Click or drag a file to this area to upload </n-text>
          <n-p depth="3" style="margin: 8px 0 0 0">
            Workbook columns: Person ID, Name, Email. Accepted rows will be added to the shared
            directory.
          </n-p>
        </n-upload-dragger>
      </n-upload>
      <n-alert v-if="preview" type="info"
        >{{ preview.accepted_count }} accepted · {{ preview.rejected_count }} rejected</n-alert
      >
      <n-button v-if="preview" :disabled="!preview.accepted_count || busy" @click="submit()"
        >Import accepted rows</n-button
      >
    </div>
  </n-modal>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { NModal, NUpload, UploadCustomRequestOptions } from 'naive-ui'
import { useOrganizationController } from '@/features/organization/composables/organizationController'
import { popupStore } from '@/app/stores/popupStore'

const props = defineProps<{ query?: import('@/shared/services/pagination').PaginationQuery }>()
const showModal = ref(false)
const upload = ref<File | null>(null)
const preview = ref<Awaited<ReturnType<typeof store.uploadPeople>> | null>(null)
const busy = ref(false)
const store = useOrganizationController()
const popup = popupStore()

function openModal() {
  upload.value = null
  preview.value = null
  showModal.value = true
}

function closeModal() {
  showModal.value = false
}

defineExpose({
  openModal
})

async function handleUploadReq({ file }: UploadCustomRequestOptions) {
  if (!file.file) return

  if (busy.value) return
  upload.value = file.file
  preview.value = null
  await submit(true)
}

async function submit(isPreview = false) {
  if (!upload.value || busy.value) return
  busy.value = true
  const formData = new FormData()
  formData.append('file', upload.value)
  if (isPreview) formData.append('preview', 'true')

  window.$loadingBar.start()
  try {
    const res = await store.uploadPeople(formData)
    if (isPreview) preview.value = res
    if (res.rejected.length) {
      const result = res.rejected
        .map((person) => {
          const errors = Object.entries(person.errors)
            .map(
              ([field, value]) =>
                `${field}: ${Array.isArray(value) ? value.join(', ') : String(value)}`
            )
            .join('\n')
          return `[Row] ${person.row}\n[Error] ${errors}`
        })
        .join('\n\n')
      popup.open(`${res.accepted_count} accepted · ${res.rejected_count} rejected`, result)
    }
    if (!isPreview) {
      await store.fetchPeople(true, props.query)
      closeModal()
    }
    window.$loadingBar.finish()
  } catch (e) {
    window.$loadingBar.error()
  } finally {
    busy.value = false
  }
}
</script>

<style scoped></style>
