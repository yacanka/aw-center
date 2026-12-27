<script setup lang="ts">
import { onBeforeUnmount, onMounted } from 'vue'
import { useConnectionPrompt } from '@/features/integrations/composables/useConnectionPrompt'

const props = defineProps<{ required?: boolean }>()
const emit = defineEmits<{ refresh: [] }>()
const promptConnection = useConnectionPrompt()
let disposed = false
async function connect() {
  if ((await promptConnection('numarator')) && !disposed) emit('refresh')
}
onMounted(() => {
  if (props.required) void connect()
})
onBeforeUnmount(() => {
  disposed = true
})
</script>

<template>
  <n-alert type="info" title="Connect Numarator to assign cover page numbers">
    <n-button text type="primary" @click="connect">Connect to Numarator</n-button>
  </n-alert>
</template>
