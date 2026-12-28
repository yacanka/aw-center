<script setup lang="ts">
import { ArrowDownload20Regular } from '@vicons/fluent'
import { errorText } from '@/shared/api/errorLanguage'

defineEmits<{ open: [event: MouseEvent] }>()
</script>

<template>
  <n-flex justify="end" class="chart-actions">
    <n-button size="small" class="png-all" @click="$emit('open', $event)">
      <template #icon><ArrowDownload20Regular aria-hidden="true" /></template>
      {{ errorText('Download all charts (PNG)', 'Tüm grafikleri indir (PNG)') }}
    </n-button>
  </n-flex>
</template>
