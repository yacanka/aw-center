<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import FileDropzone from '@/shared/components/FileDropzone.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { computed, h, ref } from 'vue'
import { NTag, type DataTableColumns } from 'naive-ui'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import {
  previewProjects,
  confirmProjects,
  type ImportPreview,
  type ImportRow
} from '../api/projectManagement'
import { describeChange, fieldNames } from '../models/management'

const t = useInterfaceText()

const emit = defineEmits<{ close: []; saved: [message: string] }>()
const file = ref<File>()
const preview = ref<ImportPreview>()
const busy = ref(false)
const error = ref<ErrorFeedback>('')
const selected = ref<string[]>([])
const previousSelection = ref<string[]>([])
const status = ref<ImportRow['status'] | null>(null)
const statuses = computed(() => ({
  new: t('New'),
  changed: t('Changed'),
  same: t('Same'),
  error: t('Error')
}))
const types = { new: 'success', changed: 'warning', same: 'default', error: 'error' } as const
const rows = computed(() => preview.value?.rows.map((row, index) => ({ ...row, id: index })) ?? [])
const filtered = computed(() =>
  rows.value.filter((row) => !status.value || row.status === status.value)
)
const options = computed(() =>
  Object.entries(statuses.value).map(([value, label]) => ({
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
const columns = computed<DataTableColumns<ImportRow & { id: number }>>(() => [
  { type: 'selection', disabled: (row) => !selectable(row) },
  { title: t('Project code'), key: 'slug', width: 145 },
  {
    title: t('Status'),
    key: 'status',
    width: 116,
    render: (row) =>
      h(NTag, { size: 'small', type: types[row.status] }, () => statuses.value[row.status])
  },
  {
    title: t('Current and proposed values'),
    key: 'changes',
    render: (row) =>
      h('div', { style: 'overflow-wrap:anywhere' }, [
        ...row.errors.map((msg) => h('p', msg)),
        ...Object.entries(row.changes).map(([key, value]) =>
          h('div', [
            h('strong', (fieldNames[key] ? t(fieldNames[key]) : key) + ' · '),
            describeChange(value.before, key, t) + ' → ' + describeChange(value.after, key, t)
          ])
        )
      ])
  }
])

function choose(input: File) {
  if (busy.value) return
  previousSelection.value = []
  error.value =
    !input.size || !/\.json$/i.test(input.name) ? t('Select a non-empty JSON file.') : ''
  file.value = error.value ? undefined : input
  preview.value = undefined
  selected.value = []
  status.value = null
  if (file.value) void inspect()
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
      t('{created} new, {updated} updated, {skipped} skipped, {errors} with errors.')
        .replace('{created}', String(result.created))
        .replace('{updated}', String(result.updated))
        .replace('{skipped}', String(result.skipped))
        .replace('{errors}', String(result.errors))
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
    <n-drawer-content :title="t('Import from file')" :closable="!busy">
      <n-space vertical size="large">
        <n-text>{{
          t(
            'Choose a JSON file and review the changes. Only selected projects are saved. Users and permissions are preserved.'
          )
        }}</n-text>
        <FileDropzone
          accept=".json"
          :busy="busy"
          :label="t('Drop a JSON file here or click to select')"
          :hint="file?.name"
          @selected="choose"
        />
        <template v-if="preview">
          <n-flex align="center">
            <n-select
              :aria-label="t('Import status')"
              v-model:value="status"
              clearable
              :options="options"
              :placeholder="t('All statuses') + ' (' + rows.length + ')'"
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
          <n-text v-if="hiddenCount" type="warning">{{
            t('{count} selected projects are hidden by the current filter.').replace(
              '{count}',
              String(hiddenCount)
            )
          }}</n-text>
          <n-flex justify="end">
            <n-button :disabled="busy" @click="emit('close')">{{ t('Cancel') }}</n-button>
            <n-button
              type="primary"
              :loading="busy"
              :disabled="!selected.length || !preview"
              @click="confirm"
              >{{
                selected.length === 1
                  ? t('Confirm 1 project')
                  : t('Confirm {count} projects').replace('{count}', String(selected.length))
              }}</n-button
            >
          </n-flex>
        </n-space>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>
