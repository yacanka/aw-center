<script setup lang="ts">
import { computed } from 'vue'
import { ArrowDownload20Regular } from '@vicons/fluent'
import { errorText } from '@/shared/api/errorLanguage'

defineEmits<{ open: [event: MouseEvent] }>()
const label = computed(() => errorText('Download all charts (PNG)', 'Tüm grafikleri indir (PNG)'))
</script>

<template>
  <n-button
    size="small"
    secondary
    class="png-all"
    :aria-label="label"
    :title="label"
    aria-haspopup="dialog"
    @click="$emit('open', $event)"
  >
    <template #icon><n-icon :component="ArrowDownload20Regular" aria-hidden="true" /></template>
  </n-button>
</template>
