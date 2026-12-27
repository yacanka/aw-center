<script setup lang="ts">
import { DocumentArrowDown20Regular } from '@vicons/fluent'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { useCompdocController } from '../composables/compdocController'

const t = useInterfaceText()
const store = useCompdocController()
</script>

<template>
  <n-button ghost type="success" :loading="store.exporting" @click="store.downloadExcel">
    <template #icon
      ><n-icon size="24"><DocumentArrowDown20Regular /></n-icon
    ></template>
    {{ t('Export all active documents to Excel') }}
  </n-button>
</template>
