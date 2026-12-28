<script setup lang="ts">
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { computed, h, ref } from 'vue'
import { NTag, type UploadFileInfo, type DataTableColumns } from 'naive-ui'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import {
  previewProjects,
  confirmProjects,
  type ImportPreview,
  type ImportRow
} from '../api/projectManagement'
import { describeChange, fieldNames } from '../models/management'

const emit = defineEmits<{ close: []; saved: [message: string] }>()
const file = ref<File>()
const preview = ref<ImportPreview>()
const busy = ref(false)
const error = ref<ErrorFeedback>('')
const selected = ref<string[]>([])
const previousSelection = ref<string[]>([])
const status = ref<ImportRow['status'] | null>(null)
const statuses = { new: 'Yeni', changed: 'Değişmiş', same: 'Aynı', error: 'Hatalı' }
const types = { new: 'success', changed: 'warning', same: 'default', error: 'error' } as const
const rows = computed(() => preview.value?.rows.map((row, index) => ({ ...row, id: index })) ?? [])
const filtered = computed(() =>
  rows.value.filter((row) => !status.value || row.status === status.value)
)
const options = computed(() =>
  Object.entries(statuses).map(([value, label]) => ({
    value,
    label: label + ' (' + rows.value.filter((row) => row.status === value).length + ')'
  }))
)
const hiddenCount = computed(
  () => selected.value.filter((slug) => !filtered.value.some((row) => row.slug === slug)).length
)
const selectable = (row: ImportRow) => row.status === 'new' || row.status === 'changed'
const checked = computed(() =>
  filtered.value
    .filter((row) => selectable(row) && selected.value.includes(row.slug))
    .map((row) => row.id)
)
function select(ids: Array<number | string>) {
  if (busy.value) return
  const visible = filtered.value.filter(selectable)
  const keep = selected.value.filter((slug) => !visible.some((row) => row.slug === slug))
  selected.value = [
    ...keep,
    ...visible.filter((row) => ids.includes(row.id)).map((row) => row.slug)
  ]
}
const columns: DataTableColumns<ImportRow & { id: number }> = [
  { type: 'selection', disabled: (row) => !selectable(row) },
  { title: 'Proje kodu', key: 'slug', width: 145 },
  {
    title: 'Durum',
    key: 'status',
    width: 116,
    render: (row) => h(NTag, { size: 'small', type: types[row.status] }, () => statuses[row.status])
  },
  {
    title: 'Mevcut ve önerilen değerler',
    key: 'changes',
    render: (row) =>
      h('div', { style: 'overflow-wrap:anywhere' }, [
        ...row.errors.map((msg) => h('p', msg)),
        ...Object.entries(row.changes).map(([key, value]) =>
          h('div', [
            h('strong', (fieldNames[key] ?? key) + ' · '),
            describeChange(value.before) + ' → ' + describeChange(value.after)
          ])
        )
      ])
  }
]

function choose(files: UploadFileInfo[]) {
  if (busy.value) return
  previousSelection.value = []
  const input = files[0]?.file
  error.value =
    input && (!input.size || !/\.json$/i.test(input.name))
      ? 'Boş olmayan bir JSON dosyası seçin.'
      : ''
  file.value = error.value ? undefined : (input ?? undefined)
  preview.value = undefined
  selected.value = []
  status.value = null
}
async function inspect() {
  if (!file.value || busy.value) return
  busy.value = true
  error.value = ''
  preview.value = undefined
  selected.value = []
  status.value = null
  try {
    preview.value = await previewProjects(file.value)
    selected.value = preview.value.rows
      .filter((row) => selectable(row) && previousSelection.value.includes(row.slug))
      .map((row) => row.slug)
    previousSelection.value = []
  } catch (e) {
    error.value = formatApiErrorFeedback(e)
  } finally {
    busy.value = false
  }
}
async function confirm() {
  if (!file.value || !preview.value || busy.value || !selected.value.length) return
  busy.value = true
  error.value = ''
  try {
    const result = await confirmProjects(
      file.value,
      preview.value.confirmation_token,
      selected.value
    )
    emit(
      'saved',
      result.created +
        ' yeni, ' +
        result.updated +
        ' güncellenen, ' +
        result.skipped +
        ' atlanan, ' +
        result.errors +
        ' hatalı proje.'
    )
  } catch (e) {
    error.value = formatApiErrorFeedback(e)
    previousSelection.value = selected.value
    preview.value = undefined
    selected.value = []
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <n-drawer
    show
    width="min(100vw, 880px)"
    :mask-closable="false"
    :close-on-esc="!busy"
    @update:show="emit('close')"
  >
    <n-drawer-content title="Dosyadan içe aktar" :closable="!busy">
      <n-space vertical size="large">
        <n-text
          >JSON dosyasını seçin ve değişiklikleri inceleyin. Yalnızca seçtiğiniz projeler
          kaydedilir. Kullanıcılar ve yetkiler korunur.</n-text
        >
        <n-upload
          accept=".json"
          :disabled="busy"
          :default-upload="false"
          :max="1"
          @update:file-list="choose"
        >
          <n-button>JSON dosyası seç</n-button>
        </n-upload>
        <n-button
          v-if="!previousSelection.length"
          :disabled="!file"
          :loading="busy"
          @click="inspect"
          >Önizle</n-button
        >
        <template v-if="preview">
          <n-flex align="center">
            <n-select
              aria-label="Aktarım durumu"
              v-model:value="status"
              clearable
              :options="options"
              :placeholder="'Tüm durumlar (' + rows.length + ')'"
              style="max-width: 14rem"
            />
            <n-text v-for="option in options" :key="option.value">{{ option.label }}</n-text>
          </n-flex>
          <n-data-table
            :columns="columns"
            :data="filtered"
            :row-key="(row: { id: number }) => row.id"
            :checked-row-keys="checked"
            :scroll-x="660"
            @update:checked-row-keys="select"
          />
        </template>
      </n-space>
      <template #footer>
        <n-space vertical style="width: 100%">
          <RecoveryAlert
            v-if="error"
            :message="error"
            :busy="busy"
            :action-label="file ? errorText('Refresh differences', 'Farkları yenile') : undefined"
            @action="inspect"
          />
          <n-text v-if="hiddenCount" type="warning"
            >{{ hiddenCount }} seçili proje etkin filtrenin dışında.</n-text
          >
          <n-flex justify="end">
            <n-button :disabled="busy" @click="emit('close')">Vazgeç</n-button>
            <n-button
              type="primary"
              :loading="busy"
              :disabled="!selected.length || !preview"
              @click="confirm"
              >{{ selected.length }} projeyi onayla</n-button
            >
          </n-flex>
        </n-space>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>
