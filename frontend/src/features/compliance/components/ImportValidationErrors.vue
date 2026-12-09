<script setup lang="ts">
import { NDataTable, type DataTableColumns } from 'naive-ui'
import type { ImportDiagnostic } from '../api/compdocImports'
import {
  diagnosticDetails,
  diagnosticDocument,
  diagnosticSource
} from '../models/importDiagnostics'

defineProps<{ errors: ImportDiagnostic[] }>()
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
    render: (error) => {
      if (error.code === 'IMPORT_STALE_DOCUMENT') return 'Document changed since export'
      if (error.code === 'IMPORT_FIELD_CONFLICT') return 'Conflicting values for the same document'
      if (error.code === 'IMPORT_CONFLICTING_COVER_PAGE_ISSUE')
        return 'Conflicting issues for the same cover page'
      return error.code
    }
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
  <n-data-table
    v-if="errors.length"
    class="import-errors"
    size="small"
    :columns="columns"
    :data="errors"
    :pagination="false"
    :scroll-x="800"
  />
</template>

<style scoped>
.import-errors :deep(.n-data-table-td) {
  overflow-wrap: anywhere;
}
</style>
