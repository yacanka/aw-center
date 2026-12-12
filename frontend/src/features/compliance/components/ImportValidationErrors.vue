<script setup lang="ts">
import { NDataTable, NTable, type DataTableColumns } from 'naive-ui'
import { useMediaQuery } from '@/shared/composables/mediaQuery'
import type { ImportDiagnostic } from '../api/compdocImports'
import {
  diagnosticDetails,
  diagnosticDocument,
  diagnosticSource
} from '../models/importDiagnostics'

defineProps<{ errors: ImportDiagnostic[] }>()
const isNarrow = useMediaQuery('(max-width: 840px)')

function problem(error: ImportDiagnostic) {
  if (error.code === 'IMPORT_STALE_DOCUMENT') return 'Document changed since export'
  if (error.code === 'IMPORT_FIELD_CONFLICT') return 'Conflicting values for the same document'
  if (error.code === 'IMPORT_CONFLICTING_COVER_PAGE_ISSUE')
    return 'Conflicting issues for the same cover page'
  return error.code
}

const columns: DataTableColumns<ImportDiagnostic> = [
  { title: 'Source', key: 'row', minWidth: 170, render: (error) => diagnosticSource(error) || '—' },
  {
    title: 'Document',
    key: 'document_name',
    minWidth: 160,
    render: (error) => diagnosticDocument(error) || '—'
  },
  {
    title: 'Problem',
    key: 'code',
    minWidth: 200,
    render: problem
  },
  {
    title: 'Validation error',
    key: 'fields',
    minWidth: 260,
    render: (error) => diagnosticDetails(error).join(' · ')
  }
]
</script>

<template>
  <n-table v-if="errors.length && isNarrow" class="import-errors-compact" size="small">
    <tbody v-for="(error, index) in errors" :key="index">
      <tr>
        <th scope="row">Source</th>
        <td>{{ diagnosticSource(error) || '—' }}</td>
      </tr>
      <tr>
        <th scope="row">Document</th>
        <td>{{ diagnosticDocument(error) || '—' }}</td>
      </tr>
      <tr>
        <th scope="row">Problem</th>
        <td>{{ problem(error) }}</td>
      </tr>
      <tr>
        <th scope="row">Validation error</th>
        <td>{{ diagnosticDetails(error).join(' · ') }}</td>
      </tr>
    </tbody>
  </n-table>
  <n-data-table
    v-else-if="errors.length"
    class="import-errors"
    size="small"
    :columns="columns"
    :data="errors"
    :pagination="false"
    :scroll-x="800"
  />
</template>

<style scoped>
.import-errors-compact {
  table-layout: fixed;
  overflow-wrap: anywhere;
}
.import-errors-compact th {
  width: 36%;
}
.import-errors :deep(.n-data-table-td) {
  overflow-wrap: anywhere;
}
</style>
