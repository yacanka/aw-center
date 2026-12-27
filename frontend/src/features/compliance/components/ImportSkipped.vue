<script setup lang="ts">
import { NAlert, NCollapse, NCollapseItem } from 'naive-ui'
import type { ImportCounts } from '../api/compdocImports'

defineProps<{ result: ImportCounts }>()
</script>

<template>
  <n-alert v-if="result.skipped_count" type="warning" :bordered="false">
    {{ result.skipped_count }} skipped due to missing permissions.
    <n-collapse v-if="result.skipped_summary?.length">
      <n-collapse-item :title="`Show skipped rows (first ${result.skipped_summary.length})`">
        <ul>
          <li v-for="(row, index) in result.skipped_summary" :key="index">
            {{ row.source_rows?.join(', ') || row.row }} ·
            {{ [row.document_no, row.document_name, row.company].filter(Boolean).join(' · ') }}
            — {{ row.fields?.permission === 'add' ? 'Add' : 'Edit' }} permission required
          </li>
        </ul>
      </n-collapse-item>
    </n-collapse>
  </n-alert>
</template>
