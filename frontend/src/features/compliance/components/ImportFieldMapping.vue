<script setup lang="ts">
import { computed, h, ref } from 'vue'
import { NSelect, type DataTableColumns } from 'naive-ui'
import { errorText as tr } from '@/shared/api/errorLanguage'
import { useMediaQuery } from '@/shared/composables/mediaQuery'
import type { DoorsImportSource, DoorsImportTargetField } from '../api/compdocImports'

const props = defineProps<{
  fields: DoorsImportTargetField[]
  columns: string[]
  mapping: Record<string, string>
  doors?: DoorsImportSource
  disabled: boolean
}>()
const emit = defineEmits<{ 'update:mapping': [links: Record<string, string>] }>()
const narrow = useMediaQuery('(max-width: 840px)')
const unlinkedOnly = ref(false)

// Keep the API's exact source names, including whitespace, on both preview and confirmation.
const byTarget = computed(
  () => new Map(Object.entries(props.mapping).map(([name, key]) => [key, name]))
)
const suggestions = computed(() => {
  const links = new Map<string, string>()
  const defaults = props.doors?.default_mapping
  if (!defaults) return links
  for (const name of props.columns) {
    if (Object.hasOwn(props.mapping, name) || !Object.hasOwn(defaults, name)) continue
    const key = defaults[name]
    if (!byTarget.value.has(key) && !links.has(key)) links.set(key, name)
  }
  return links
})

const rows = computed(() =>
  props.fields
    .filter((field) => !unlinkedOnly.value || !byTarget.value.has(field.key))
    .sort((a, b) => Number(b.required) - Number(a.required))
    .map((field) => {
      const source = byTarget.value.get(field.key)
      const summaries = props.doors?.column_summaries
      const summary =
        source !== undefined && summaries && Object.hasOwn(summaries, source)
          ? summaries[source]
          : undefined
      return {
        key: field.key,
        label: field.label + (field.required ? ' *' : ''),
        source,
        examples: summary?.examples.join(' · ') || '—',
        populated: summary ? summary.populated_count + ' / ' + props.doors?.row_count : '—'
      }
    })
)
type Row = (typeof rows.value)[number]

function select(key: string, name: string | null) {
  if (props.disabled || (name != null && Object.hasOwn(props.mapping, name))) return
  const next = new Map(byTarget.value)
  if (name == null || name === '') next.delete(key)
  else {
    next.set(key, name)
    if (props.doors) unlinkedOnly.value = false
  }
  emitLinks(next)
}

function emitLinks(next: Map<string, string>) {
  emit('update:mapping', Object.fromEntries(Array.from(next, ([key, name]) => [name, key])))
}

function applySuggestions() {
  if (props.disabled) return
  unlinkedOnly.value = false
  emitLinks(new Map([...byTarget.value, ...suggestions.value]))
}

const sourceTitle = computed(() =>
  props.doors ? tr('DOORS field', 'DOORS alanı') : tr('Excel column', 'Excel sütunu')
)
const examplesTitle = tr('Exported examples', 'Örnek değerler')
const countTitle = tr('Populated objects', 'Dolu obje')
function picker(row: Row) {
  const suggested = suggestions.value.get(row.key)
  return h(NSelect, {
    value: row.source ?? null,
    clearable: true,
    filterable: true,
    disabled: props.disabled,
    inputProps: { 'aria-label': row.label + ' · ' + sourceTitle.value },
    placeholder: suggested
      ? tr('Suggested · ', 'Öneri · ') + suggested
      : tr('Not linked', 'Eşleştirilmedi'),
    options: props.columns.map((name) => ({
      label: name,
      value: name,
      disabled: name !== row.source && Object.hasOwn(props.mapping, name)
    })),
    'onUpdate:value': (name: string | null) => select(row.key, name)
  })
}
const tableColumns = computed<DataTableColumns<Row>>(() => {
  const label = 'Compliance Docs ' + tr('field', 'alanı')
  if (narrow.value)
    return [
      {
        title: label + ' → ' + sourceTitle.value,
        key: 'field',
        render: (row) =>
          h('div', { class: 'mapping-field' }, [
            h('strong', row.label),
            picker(row),
            props.doors && row.source
              ? [
                  h('span', examplesTitle + ': ' + row.examples),
                  h('span', countTitle + ': ' + row.populated)
                ]
              : null
          ])
      }
    ]
  const columns: DataTableColumns<Row> = [
    { title: label, key: 'label', width: props.doors ? '24%' : '42%' },
    { title: sourceTitle.value, key: 'source', render: picker, width: props.doors ? '32%' : '58%' }
  ]
  if (props.doors)
    columns.push(
      { title: examplesTitle, key: 'examples' },
      { title: countTitle, key: 'populated', width: 145, align: 'center' }
    )
  return columns
})
</script>
<template>
  <n-flex vertical>
    <n-flex align="center" justify="space-between">
      <n-text strong
        >{{ tr('Linked fields', 'Eşleşen alanlar') }} · {{ byTarget.size }} /
        {{ fields.length }}</n-text
      >
      <n-flex>
        <n-button
          v-if="doors && suggestions.size"
          size="small"
          :disabled="disabled"
          @click="applySuggestions"
          >{{ tr('Apply suggested links', 'Önerileri uygula') }}</n-button
        >
        <n-button
          v-if="unlinkedOnly || (byTarget.size && byTarget.size < fields.length)"
          size="small"
          @click="unlinkedOnly = !unlinkedOnly"
          >{{
            unlinkedOnly
              ? tr('Review all fields', 'Tüm alanları göster')
              : tr('Show unlinked fields', 'Eşleşmeyen alanları göster')
          }}</n-button
        >
      </n-flex>
    </n-flex>
    <n-data-table
      class="mapping-table"
      :data="rows"
      :columns="tableColumns"
      :row-key="(row: Row) => row.key"
      size="small"
      table-layout="fixed"
      :max-height="narrow ? undefined : '43vh'"
      :pagination="false"
    />
    <n-text depth="3">{{
      tr(
        '* Required. Unlinked fields are not imported.',
        '* Zorunlu alan. Eşleşmeyen alanlar aktarılmaz.'
      )
    }}</n-text>
  </n-flex>
</template>
<style scoped>
.mapping-table :deep(.n-data-table-td) {
  overflow-wrap: anywhere;
}
.mapping-table :deep(.mapping-field) {
  display: grid;
  gap: 6px;
  grid-template-columns: minmax(0, 1fr);
}
</style>
