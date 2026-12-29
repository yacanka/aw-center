<script setup lang="ts">
import { NDataTable, NTable, type DataTableColumns } from 'naive-ui'
import { useMediaQuery } from '@/shared/composables/mediaQuery'
import { errorText } from '@/shared/api/errorLanguage'
import type { ImportDiagnostic } from '../api/compdocImports'
import {
  diagnosticDetails,
  diagnosticDocument,
  diagnosticSource
} from '../models/importDiagnostics'

defineProps<{ errors: ImportDiagnostic[]; total?: number }>()
const isNarrow = useMediaQuery('(max-width: 840px)')

function problem(error: ImportDiagnostic) {
  if (error.code === 'IMPORT_STALE_DOCUMENT')
    return errorText('Compare with the latest document.', 'Güncel belgeyle karşılaştırın.')
  if (error.code === 'IMPORT_FIELD_CONFLICT')
    return errorText(
      'Conflicting values for the same document',
      'Aynı belgedeki değerleri eşitleyin.'
    )
  if (error.code === 'IMPORT_CONFLICTING_COVER_PAGE_ISSUE')
    return errorText(
      'Use one issue for the shared cover page.',
      'Ortak kapak için tek revizyon kullanın.'
    )
  if (error.code === 'IMPORT_IDENTITY_CONFLICT')
    return errorText(
      'Check the document name, number and company.',
      'Belge adı, numarası ve şirketi kontrol edin.'
    )
  return errorText(
    'Correct the indicated fields and validate again.',
    'Belirtilen alanları düzeltip tekrar doğrulayın.'
  )
}

const columns: DataTableColumns<ImportDiagnostic> = [
  {
    title: errorText('Source', 'Kaynak'),
    key: 'row',
    minWidth: 170,
    render: (error) => diagnosticSource(error) || '—'
  },
  {
    title: errorText('Document', 'Belge'),
    key: 'document_name',
    minWidth: 160,
    render: (error) => diagnosticDocument(error) || '—'
  },
  {
    title: errorText('Problem', 'Sorun'),
    key: 'code',
    minWidth: 200,
    render: problem
  },
  {
    title: errorText('Validation error', 'Doğrulama hatası'),
    key: 'fields',
    minWidth: 260,
    render: (error) => diagnosticDetails(error).join(' · ')
  }
]
</script>

<template>
  <details v-if="errors.length" :open="errors.length <= 3">
    <summary>
      {{ errorText('Show rows with errors', 'Hatalı satırları göster') }}
      ({{ errors.length }}/{{ total ?? errors.length }})
    </summary>
    <n-table v-if="errors.length && isNarrow" class="import-errors-compact" size="small">
      <tbody v-for="(error, index) in errors" :key="index">
        <tr>
          <th scope="row">{{ errorText('Source', 'Kaynak') }}</th>
          <td>{{ diagnosticSource(error) || '—' }}</td>
        </tr>
        <tr>
          <th scope="row">{{ errorText('Document', 'Belge') }}</th>
          <td>{{ diagnosticDocument(error) || '—' }}</td>
        </tr>
        <tr>
          <th scope="row">{{ errorText('Problem', 'Sorun') }}</th>
          <td>{{ problem(error) }}</td>
        </tr>
        <tr>
          <th scope="row">{{ errorText('Validation error', 'Doğrulama hatası') }}</th>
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
  </details>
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
