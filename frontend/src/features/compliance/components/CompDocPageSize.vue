<script setup lang="ts">
import { ChevronDown16Regular } from '@vicons/fluent'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import type { PaginationInfo } from 'naive-ui'
defineProps<{ info: PaginationInfo }>()
const emit = defineEmits<{ change: [size: number] }>()
const t = useInterfaceText()
const sizes = [8, 10, 20, 25, 50, 100, 200].map((key) => ({ key, label: String(key) }))
</script>
<template>
  <div class="page-range">
    <span
      >{{ info.itemCount ? info.startIndex + 1 + '–' + (info.endIndex + 1) : 0 }} {{ t('of') }}
      {{ info.itemCount ?? 0 }}</span
    >
    <n-input-number
      :value="info.pageSize"
      :input-props="{ 'aria-label': t('Page Size') }"
      :min="1"
      :max="200"
      :precision="0"
      :show-button="false"
      :update-value-on-input="false"
      @update:value="(size: number | null) => size && emit('change', size)"
    >
      <template #suffix>
        <n-dropdown
          trigger="click"
          :options="sizes"
          @select="(size: number) => emit('change', size)"
        >
          <n-button text aria-haspopup="menu" icon-placement="right"
            ><template #icon><ChevronDown16Regular /></template>{{ t('per page') }}</n-button
          >
        </n-dropdown>
      </template>
    </n-input-number>
  </div>
</template>
<style scoped>
.page-range {
  display: flex;
  align-items: center;
  gap: 14px;
  font-variant-numeric: tabular-nums;
  flex-wrap: wrap;
}
.n-input-number {
  width: 128px;
}
</style>
