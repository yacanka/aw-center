<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { formatApiError, getApiErrorCode } from '@/shared/api/apiError'

const props = defineProps<{ error: unknown }>()
const router = useRouter()
const reconnect = computed(() =>
  [
    'JIRA_SESSION_REQUIRED',
    'JIRA_SESSION_INVALID',
    'JIRA_SAVED_TOKEN_INVALID',
    'JIRA_RECONNECT_REQUIRED'
  ].includes(getApiErrorCode(props.error) || '')
)
const connectionUrl = router.resolve({ name: 'integrations', query: { connect: 'jira' } }).href
</script>
<template>
  <n-alert type="error" role="alert" title="Could not load subtask fields">
    <n-space vertical align="start">
      <span class="error-detail">{{ formatApiError(error) }}</span>
      <n-button
        v-if="reconnect"
        tag="a"
        :href="connectionUrl"
        target="_blank"
        rel="noopener noreferrer"
        size="small"
      >
        Reconnect Jira in a new tab
      </n-button>
    </n-space>
  </n-alert>
</template>
<style scoped>
.error-detail {
  white-space: pre-line;
  overflow-wrap: anywhere;
}
</style>
