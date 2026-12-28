<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import { isJiraConnectionError } from '../composables/useJiraConnectionNavigation'

defineProps<{ error: unknown }>()
const emit = defineEmits<{ retry: [] }>()
</script>
<template>
  <n-alert
    type="error"
    role="alert"
    :title="errorText('Could not load subtask fields', 'Alt görev alanları yüklenemedi')"
  >
    <n-space vertical align="start">
      <span class="error-detail"><ErrorMessage :message="formatApiErrorFeedback(error)" /></span>
      <n-button size="small" @click="emit('retry')">{{
        isJiraConnectionError(error)
          ? errorText('Reconnect', 'Yeniden bağlan')
          : errorText('Retry', 'Tekrar dene')
      }}</n-button>
    </n-space>
  </n-alert>
</template>
<style scoped>
.error-detail {
  white-space: pre-line;
  overflow-wrap: anywhere;
}
</style>
