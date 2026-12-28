<script setup lang="ts">
import { computed, ref } from 'vue'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import type { IColumnSetting, ICompDocFieldMetadata } from '../models/compdocs'
import type { useCompdocRemoteTable } from '../composables/remoteTable'
import { createAllColumnSettings, createDefaultColumnSettings } from '../api/compdocColumns'
import CompDocColumnSettings from './CompDocColumnSettings.vue'

const props = defineProps<{
  table: ReturnType<typeof useCompdocRemoteTable>
  fields: ICompDocFieldMetadata[]
}>()
const t = useInterfaceText()
const mode = ref<'filters' | 'columns' | null>(null)
const columns = ref<IColumnSetting[]>([])
const values = ref<Record<string, string | string[] | null>>({})
const dates = ref<Record<string, { date: string | null; type: string }>>({})
const operators = ['==', '!=', '<', '<=', '>', '>='].map((value) => ({ label: value, value }))
const ordering = ref<string | null>(null)
const sortOptions = computed(() =>
  props.fields
    .filter((field) => field.sortable)
    .flatMap(({ key, label }) => [
      { label: label + ' ↑', value: key },
      { label: label + ' ↓', value: '-' + key }
    ])
)
const fields = computed(() => props.fields.filter((field) => field.filter_kind !== 'none'))
const sources = computed(() => props.table.optionSources())
function choices(field: ICompDocFieldMetadata) {
  if (field.option_source === 'panels') return sources.value.panels
  if (field.option_source === 'atas') return sources.value.atas
  return field.choices.flatMap(({ value, label }) =>
    typeof value === 'boolean' ? [] : [{ value, label }]
  )
}
function open(panel: 'filters' | 'columns') {
  if (panel === 'columns')
    columns.value = props.table.settings.state.list.map((column) => ({ ...column }))
  else {
    const draft = props.table.filterDraft()
    ordering.value = draft.ordering
    values.value = {}
    dates.value = {}
    for (const field of fields.value) {
      const value = draft.filters[field.key]
      if (field.filter_kind === 'date') {
        const filter = value as { date: string; type: string } | undefined
        dates.value[field.key] = {
          type: filter?.type || '==',
          date: filter?.date?.replace(/^(\d{4})-(\d{2})-(\d{2})$/, '$3.$2.$1') ?? null
        }
      } else if (typeof value === 'string' || Array.isArray(value)) values.value[field.key] = value
    }
  }
  mode.value = panel
}
function apply() {
  if (mode.value === 'columns') {
    props.table.settings.state.list = columns.value
    props.table.settings.apply()
  } else {
    const filters: Record<string, unknown> = { ...values.value }
    for (const [key, filter] of Object.entries(dates.value))
      if (filter.date) filters[key] = { ...filter }
    props.table.applyFilters(filters, ordering.value)
  }
  mode.value = null
}
defineExpose({ open })
</script>
<template>
  <n-drawer
    :show="!!mode"
    :width="mode === 'columns' ? 'min(760px, 100vw)' : 'min(430px, 100vw)'"
    @update:show="mode = $event ? mode : null"
  >
    <n-drawer-content
      closable
      :title="mode === 'columns' ? t('Columns') : t('Filters')"
      :native-scrollbar="false"
    >
      <n-space v-if="mode === 'columns'" vertical :size="20">
        <n-flex>
          <n-button @click="columns = createDefaultColumnSettings(props.fields)"
            >Recommended columns</n-button
          >
          <n-button @click="columns = createAllColumnSettings(props.fields)">All columns</n-button>
        </n-flex>
        <CompDocColumnSettings v-model:settings="columns" :fields="props.fields" />
      </n-space>
      <template v-else-if="mode === 'filters'">
        <n-form-item label="Sort by"
          ><n-select
            v-model:value="ordering"
            :options="sortOptions"
            clearable
            filterable
            placeholder="Default order"
        /></n-form-item>
        <n-form-item v-for="field in fields" :key="field.key" :label="field.label">
          <n-select
            v-if="field.filter_kind === 'select'"
            v-model:value="values[field.key]"
            :options="choices(field)"
            multiple
            clearable
            filterable
            :aria-label="field.label"
          />
          <n-flex v-else-if="field.filter_kind === 'date' && dates[field.key]" :wrap="false">
            <n-select
              v-model:value="dates[field.key].type"
              :options="operators"
              style="width: 82px"
              :aria-label="field.label + ' operator'"
            />
            <n-date-picker
              v-model:formatted-value="dates[field.key].date"
              type="date"
              format="dd.MM.yyyy"
              value-format="dd.MM.yyyy"
              clearable
              :first-day-of-week="0"
            />
          </n-flex>
          <n-input
            v-else
            :value="String(values[field.key] || '')"
            @update:value="values[field.key] = $event"
            clearable
            :input-props="{ 'aria-label': field.label }"
          />
        </n-form-item>
      </template>
      <template #footer>
        <n-flex
          ><n-button @click="mode = null">Cancel</n-button
          ><n-button type="primary" @click="apply">Apply</n-button></n-flex
        >
      </template>
    </n-drawer-content>
  </n-drawer>
</template>
