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
        ref="picker"
        :file-list="[]"
        :show-file-list="false"
        directory-dnd
        :default-upload="false"
        :disabled="busy"
        :max="1"
        accept=".xlsm,.xlsx"
        @change="selectWorkbook"
      >
        <n-upload-dragger>
          <n-text style="font-size: 16px">{{
            upload?.name || 'Click or drag a workbook here'
          }}</n-text>
          <n-p depth="3" style="margin: 8px 0 0 0">
            Workbook columns: Person ID, Name, Email. Accepted rows will be added to the shared
            directory.
          </n-p>
        </n-upload-dragger>
      </n-upload>
      <n-alert v-if="fileError" type="error">{{
        errorText(fileError, 'Boş olmayan bir .xlsx veya .xlsm dosyası seçin.')
      }}</n-alert>
      <n-button
        v-if="!preview"
        type="primary"
        :disabled="!upload || busy"
        :loading="busy"
        @click="submit(true)"
        >Upload and review</n-button
      >
      <n-alert v-if="preview" :type="preview.rejected_count ? 'warning' : 'info'" role="status">
        {{
          errorText(
            `${preview.accepted_count} accepted · ${preview.rejected_count} rejected. No changes saved yet.`,
            `${preview.accepted_count} geçerli · ${preview.rejected_count} hatalı. Henüz kaydedilmedi.`
          )
        }}
        <details v-if="preview.rejected.length">
          <summary>
            {{ errorText('Show rows with errors', 'Hatalı satırları göster') }} ({{
              preview.rejected.length
            }}/{{ preview.rejected_count }})
          </summary>
          <ul>
            <li v-for="item in preview.rejected" :key="item.row">{{ describeRow(item) }}</li>
          </ul>
        </details>
      </n-alert>
      <n-button
        type="primary"
        v-if="preview"
        :disabled="!preview.accepted_count || busy"
        @click="submit()"
        >Import accepted rows</n-button
      >
      <n-button
        v-if="preview?.rejected_count || fileError"
        :disabled="busy"
        @click="picker?.openOpenFileDialog()"
        >{{ errorText('Choose corrected file', 'Düzeltilmiş dosyayı seç') }}</n-button
      >
    </div>
  </n-modal>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { NModal, NUpload, type UploadInst } from 'naive-ui'
import { errorText } from '@/shared/api/errorLanguage'
import { useWorkbookSelection } from '@/shared/composables/useWorkbookSelection'
import { useOrganizationController } from '@/features/organization/composables/organizationController'
import { popupStore } from '@/app/stores/popupStore'

const props = defineProps<{ query?: import('@/shared/services/pagination').PaginationQuery }>()
const showModal = ref(false)
const { workbook: upload, fileError, selectWorkbook, resetWorkbook } = useWorkbookSelection()
type PeopleImport = Awaited<ReturnType<typeof store.uploadPeople>>
const picker = ref<UploadInst>()
const preview = ref<PeopleImport | null>(null)
const busy = ref(false)
const store = useOrganizationController()
const popup = popupStore()

function describeRow(item: PeopleImport['rejected'][number]) {
  const issues = Object.keys(item.errors).map((field) => {
    if (field === 'email') return errorText('Invalid email address.', 'E-posta adresini düzeltin.')
    if (field === 'person_id')
      return errorText(
        'Check the person ID for duplicates or missing values.',
        'Kişi numarasını kontrol edin. Boş veya tekrarlı olabilir.'
      )
    if (field === 'name') return errorText('Check the name.', 'Adı kontrol edin.')
    return errorText(
      'Check the person ID, name and email.',
      'Kişi numarasını, adı ve e-postayı kontrol edin.'
    )
  })
  return [errorText(`Row ${item.row}`, `${item.row}. satır`), ...new Set(issues)].join(' · ')
}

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
    if (isPreview) {
      preview.value = res
    } else {
      // A directory refresh failure cannot undo an already committed import.
      resetWorkbook()
      closeModal()
      if (res.rejected.length) {
        popup.open(
          errorText(
            `${res.accepted_count} imported · ${res.rejected_count} rejected`,
            `${res.accepted_count} aktarıldı · ${res.rejected_count} hatalı`
          ),
          res.rejected.map(describeRow).join('\n')
        )
      }
      await store.fetchPeople(true, props.query)
    }
    window.$loadingBar.finish()
  } catch {
    if (!isPreview) preview.value = null
    window.$loadingBar.error()
  } finally {
    busy.value = false
  }
}
</script>

<style scoped></style>
