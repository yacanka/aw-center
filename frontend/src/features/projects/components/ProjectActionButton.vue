<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { computed, ref } from 'vue'
import {
  ArrowClockwise20Regular,
  ArrowDownload20Regular,
  ArrowUpload20Regular
} from '@vicons/fluent'

const t = useInterfaceText()

const actions = computed(() => ({
  refresh: { label: t('Refresh'), icon: ArrowClockwise20Regular },
  import: { label: t('Import from file'), icon: ArrowUpload20Regular },
  export: { label: t('Export all projects'), icon: ArrowDownload20Regular }
}))
const props = defineProps<{
  action: keyof typeof actions.value
  loading?: boolean
  disabled?: boolean
}>()
const emit = defineEmits<{ click: [] }>()
const actionInfo = computed(() => actions.value[props.action])
const focused = ref(false)

function activate() {
  focused.value = false
  emit('click')
}
</script>

<template>
  <n-tooltip :show="focused || undefined">
    <template #trigger>
      <n-button
        circle
        :aria-label="actionInfo.label"
        :aria-busy="loading"
        :disabled="disabled || loading"
        :loading="loading"
        @focus="focused = true"
        @blur="focused = false"
        @keydown.esc="focused = false"
        @click="activate"
      >
        <template #icon>
          <n-icon :component="actionInfo.icon" :size="20" aria-hidden="true" />
        </template>
      </n-button>
    </template>
    {{ actionInfo.label }}
  </n-tooltip>
</template>
