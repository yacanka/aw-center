<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { NAlert, NButton, NSpace } from 'naive-ui'
import type { ErrorFeedback } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import ErrorMessage from './ErrorMessage.vue'

const props = defineProps<{
  message: ErrorFeedback
  code?: string
  actionLabel?: string
  secondaryLabel?: string
  busy?: boolean
}>()
defineEmits<{ action: []; secondary: [] }>()
const expanded = ref(false)
const safeCode = computed(() =>
  typeof props.code === 'string' && /^[A-Z][A-Z0-9_]{1,63}$/.test(props.code) ? props.code : ''
)
watch(
  [() => (typeof props.message === 'string' ? props.message : props.message.detail), safeCode],
  () => {
    expanded.value = false
  }
)
</script>

<template>
  <n-alert v-if="message" type="error" role="alert" :show-icon="true">
    <ErrorMessage :message="message" />
    <n-space
      v-if="actionLabel || secondaryLabel || safeCode"
      align="center"
      class="recovery-actions"
    >
      <n-button
        v-if="actionLabel"
        type="primary"
        size="small"
        :disabled="busy"
        @click="$emit('action')"
      >
        {{ actionLabel }}
      </n-button>
      <n-button v-if="secondaryLabel" size="small" :disabled="busy" @click="$emit('secondary')">
        {{ secondaryLabel }}
      </n-button>
      <n-button v-if="safeCode" text :aria-expanded="expanded" @click="expanded = !expanded">
        {{ errorText('Technical details', 'Teknik detaylar') }} {{ expanded ? '▴' : '▾' }}
      </n-button>
    </n-space>
    <div v-if="expanded && safeCode" class="recovery-code">
      {{ errorText('Error code', 'Hata kodu') }} · {{ safeCode }}
    </div>
  </n-alert>
</template>

<style scoped>
.recovery-actions,
.recovery-code {
  margin-block-start: 0.625rem;
  overflow-wrap: anywhere;
}
.recovery-actions :deep(.n-button) {
  max-width: 100%;
  white-space: normal;
  height: auto;
  min-height: 30px;
}
</style>
