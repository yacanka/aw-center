<template>
  <n-modal
    v-model:show="showModal"
    :closable="!busy"
    :mask-closable="!busy"
    :close-on-esc="!busy"
    preset="dialog"
    title="Import shared people directory"
    centered
    class="app-modal app-modal--small"
  >
    <div class="modal-content">
      <n-upload
        directory-dnd
        :default-upload="false"
        :disabled="busy"
        :max="1"
        accept=".xlsm,.xlsx"
        @change="selectWorkbook"
      >
        <n-upload-dragger>
          <n-text style="font-size: 16px"> Click or drag a workbook here </n-text>
          <n-p depth="3" style="margin: 8px 0 0 0">
            Workbook columns: Person ID, Name, Email. Accepted rows will be added to the shared
            directory.
          </n-p>
        </n-upload-dragger>
      </n-upload>
      <n-alert v-if="fileError" type="error">{{ fileError }}</n-alert>
      <n-button
        v-if="!preview"
        type="primary"
        :disabled="!upload || busy"
        :loading="busy"
        @click="submit(true)"
        >Upload and review</n-button
      >
      <n-alert v-if="preview" type="info"
        >{{ preview.accepted_count }} accepted · {{ preview.rejected_count }} rejected</n-alert
      >
      <n-button
        type="primary"
        v-if="preview"
        :disabled="!preview.accepted_count || busy"
        @click="submit()"
        >Import accepted rows</n-button
      >
    </div>
  </n-modal>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { NModal, NUpload } from 'naive-ui'
import { useWorkbookSelection } from '@/shared/composables/useWorkbookSelection'
import { useOrganizationController } from '@/features/organization/composables/organizationController'
import { popupStore } from '@/app/stores/popupStore'

const props = defineProps<{ query?: import('@/shared/services/pagination').PaginationQuery }>()
const showModal = ref(false)
const { workbook: upload, fileError, selectWorkbook, resetWorkbook } = useWorkbookSelection()
const preview = ref<Awaited<ReturnType<typeof store.uploadPeople>> | null>(null)
const busy = ref(false)
const store = useOrganizationController()
const popup = popupStore()

function openModal() {
  resetWorkbook()
  preview.value = null
  showModal.value = true
}

function closeModal() {
  showModal.value = false
}

defineExpose({
  openModal
})

watch(
  upload,
  () => {
    preview.value = null
  },
  { flush: 'sync' }
)

async function submit(isPreview = false) {
  if (!upload.value || busy.value || (!isPreview && !preview.value?.accepted_count)) return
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
