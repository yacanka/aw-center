<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { formatApiErrorFeedback } from '@/shared/api/apiError'

defineProps<{ error: unknown }>()
const emit = defineEmits<{ retry: [] }>()
</script>
<template>
  <n-alert type="error" role="alert" title="Could not load subtask fields">
    <n-space vertical align="start">
      <span class="error-detail"><ErrorMessage :message="formatApiErrorFeedback(error)" /></span>
      <n-button size="small" @click="emit('retry')">Retry</n-button>
    </n-space>
  </n-alert>
</template>
<style scoped>
.error-detail {
  white-space: pre-line;
  overflow-wrap: anywhere;
}
</style>
