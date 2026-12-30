<template>
  <n-modal
    v-model:show="showModal"
    :closable="!busy"
    :mask-closable="!busy"
    :close-on-esc="!busy"
    preset="card"
    :title="title"
    :aria-label="title"
    aria-describedby="people-upload-description"
    class="app-modal app-modal--small"
  >
    <n-space vertical :size="16">
      <n-text id="people-upload-description" depth="2">
        {{
          errorText(
            'Add people to the shared directory from an Excel workbook.',
            'Excel çalışma kitabından ortak kişi dizinine kayıt ekleyin.'
          )
        }}
      </n-text>
      <n-upload
        ref="picker"
        :file-list="[]"
        :show-file-list="false"
        directory-dnd
        :default-upload="false"
        :disabled="busy"
        :max="1"
        accept=".xlsm,.xlsx"
        trigger-style="width: 100%"
        @change="onWorkbook"
      >
        <n-upload-dragger class="people-upload-dropzone" :class="{ 'has-workbook': upload }">
          <div v-if="upload" class="people-upload-file">
            <span class="people-upload-icon" aria-hidden="true">
              <n-icon :component="DocumentTable24Regular" :size="24" />
            </span>
            <n-text strong class="people-upload-filename">{{ upload.name }}</n-text>
            <n-button
              size="small"
              :loading="busy && !preview"
              :disabled="busy"
              @click.stop="picker?.openOpenFileDialog()"
            >
              {{ chooseFileLabel }}
            </n-button>
          </div>
          <n-space v-else vertical align="center" :size="10">
            <span class="people-upload-icon" aria-hidden="true">
              <n-icon :component="ArrowUpload24Regular" :size="24" />
            </span>
            <n-text strong>{{
              errorText('Drop an Excel workbook here', 'Excel dosyasını buraya bırakın')
            }}</n-text>
            <n-button
              secondary
              type="primary"
              :disabled="busy"
              @click.stop="picker?.openOpenFileDialog()"
            >
              {{ chooseFileLabel }}
            </n-button>
            <n-text depth="3">.xlsx, .xlsm</n-text>
          </n-space>
        </n-upload-dragger>
      </n-upload>
      <n-text depth="3">
        {{
          errorText(
            'Required columns: Person ID, Name, Email.',
            'Gerekli sütunlar: Kişi numarası, Ad, E-posta.'
          )
        }}
      </n-text>
      <n-alert v-if="fileError" type="error">{{
        errorText(fileError, 'Boş olmayan bir .xlsx veya .xlsm dosyası seçin.')
      }}</n-alert>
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
    </n-space>
    <template #footer>
      <n-flex justify="end" size="small">
        <n-button :disabled="busy" @click="closeModal">{{ errorText('Cancel', 'İptal') }}</n-button>
        <n-button
          v-if="preview"
          type="primary"
          :disabled="busy || !upload || !preview.accepted_count"
          :loading="busy"
          @click="submit(false)"
        >
          {{ errorText('Import accepted rows', 'Geçerli satırları içe aktar') }}
        </n-button>
      </n-flex>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { NModal, NUpload, useThemeVars, type UploadInst, type UploadOnChange } from 'naive-ui'
import { ArrowUpload24Regular, DocumentTable24Regular } from '@vicons/fluent'
import { errorText } from '@/shared/api/errorLanguage'
import { useWorkbookSelection } from '@/shared/composables/useWorkbookSelection'
import { useOrganizationController } from '@/features/organization/composables/organizationController'
import { popupStore } from '@/app/stores/popupStore'

const props = defineProps<{ query?: import('@/shared/services/pagination').PaginationQuery }>()
const themeVars = useThemeVars()
const title = computed(() =>
  errorText('Import shared people directory', 'Ortak kişi dizinine içe aktar')
)
const showModal = ref(false)
const { workbook: upload, fileError, selectWorkbook, resetWorkbook } = useWorkbookSelection()
type PeopleImport = Awaited<ReturnType<typeof store.uploadPeople>>
const picker = ref<UploadInst>()
const preview = ref<PeopleImport | null>(null)
const busy = ref(false)
const store = useOrganizationController()
const popup = popupStore()
const chooseFileLabel = computed(() => {
  if (preview.value?.rejected_count || fileError.value) {
    return errorText('Choose corrected file', 'Düzeltilmiş dosyayı seç')
  }
  return upload.value
    ? errorText('Change file', 'Dosyayı değiştir')
    : errorText('Choose file', 'Dosya seç')
})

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

const onWorkbook: UploadOnChange = (event) => {
  if (busy.value) return
  preview.value = null
  selectWorkbook(event)
  if (upload.value) void submit(true)
}

async function submit(isPreview: boolean) {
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
      preview.value = null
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

<style scoped>
.people-upload-dropzone {
  padding: 20px 16px;
}

.people-upload-dropzone.has-workbook {
  padding: 12px;
}

.people-upload-icon {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: v-bind('themeVars.borderRadius');
  color: v-bind('themeVars.primaryColor');
  background-color: color-mix(in srgb, v-bind('themeVars.primaryColor') 14%, transparent);
}

.people-upload-file {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 12px;
  text-align: start;
}

.people-upload-filename {
  flex: 1 1 8rem;
  overflow-wrap: anywhere;
}
</style>
