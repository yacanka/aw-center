<template>
  <n-space v-if="progress" vertical size="small">
    <n-text role="status">{{ labels[progress.phase] }}</n-text>
    <n-progress
      type="line"
      aria-label="Import progress"
      :percentage="progress.percentage"
      :processing="progress.phase !== 'complete' && progress.phase !== 'failed'"
      :status="progress.phase === 'failed' ? 'error' : 'default'"
    />
    <n-text v-if="progress.total" depth="3">
      {{ progress.processed }} / {{ progress.total }} documents
    </n-text>
  </n-space>
</template>

<script setup lang="ts">
import { NProgress, NSpace, NText } from 'naive-ui'
import type { ImportProgress } from '../api/compdocImports'

defineProps<{ progress: ImportProgress | null }>()

const labels: Record<ImportProgress['phase'], string> = {
  uploading: 'Uploading Excel file…',
  reading: 'Reading import data…',
  matching: 'Matching documents…',
  validating: 'Validating documents…',
  checking: 'Checking panels and covers…',
  saving: 'Saving documents…',
  finalizing: 'Finalizing import…',
  complete: 'Processing complete.',
  failed: 'Processing failed.',
  doors_queued: 'Waiting for the DOORS worker…',
  doors_export: 'Reading the DOORS module…',
  doors_fields: 'Loading DOORS fields…'
}
</script>
