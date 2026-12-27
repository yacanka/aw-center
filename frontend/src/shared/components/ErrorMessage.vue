<script setup lang="ts">
import { computed } from 'vue'
import type { ErrorFeedback } from '@/shared/api/apiError'

const props = defineProps<{ message: ErrorFeedback }>()
const text = computed(() => {
  const message = props.message
  if (typeof message === 'string') return message
  const detail = message.detail.trim()
  const hint = message.hint.trim()
  if (!hint || detail.endsWith(hint)) return detail
  if (!detail) return hint
  return detail + (/[.!?…:]$/.test(detail) ? ' ' : '. ') + hint
})
</script>

<template>
  <span class="error-feedback">{{ text }}</span>
</template>

<style scoped>
.error-feedback {
  max-width: 100%;
  min-width: 0;
  overflow-wrap: anywhere;
  white-space: pre-line;
}
</style>
