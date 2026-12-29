<script setup lang="ts">
import type { ErrorFeedback } from '@/shared/api/apiError'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { useThemeVars } from 'naive-ui'
defineProps<{
  title: string
  description: string
  loading: boolean
  error: ErrorFeedback
  empty: string
  count: number
}>()
defineEmits<{ retry: [] }>()
const theme = useThemeVars()
</script>
<template>
  <n-card class="directory">
    <header>
      <div>
        <h2>{{ title }}</h2>
        <p v-if="description">{{ description }}</p>
      </div>
      <n-flex size="small"><slot name="actions" /></n-flex>
    </header>
    <div class="filters"><slot name="filters" /></div>
    <n-alert v-if="error" type="error"
      ><n-flex align="center"
        ><ErrorMessage :message="error" />
        <n-button size="small" @click="$emit('retry')">Retry</n-button></n-flex
      ></n-alert
    >
    <n-spin v-else :show="loading" :aria-busy="loading">
      <template v-if="count">
        <slot name="records"
          ><n-list><slot /></n-list
        ></slot>
      </template>
      <n-empty v-else-if="!loading" :description="empty" />
      <div v-else class="loading-space" />
    </n-spin>
    <div v-if="!error && count" class="pagination"><slot name="pagination" /></div>
  </n-card>
</template>
<style scoped>
.directory {
  min-width: 0;
  container-type: inline-size;
}
header,
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
h2 {
  margin: 0;
  font-size: 20px;
  color: v-bind('theme.textColor1');
}
p {
  margin: 4px 0 0;
  color: v-bind('theme.textColor2');
}
.filters {
  margin-block: 20px 8px;
}
.filters :deep(.n-input),
.filters :deep(.n-select) {
  max-width: var(--organization-filter-width, 30rem);
}
:deep(.record) {
  display: grid;
  align-items: center;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
  gap: 16px;
  overflow-wrap: anywhere;
}
:deep(.record small) {
  display: block;
  color: v-bind('theme.textColor2');
}
:deep(.record strong) {
  color: v-bind('theme.textColor1');
}
.pagination {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-items: center;
  gap: 12px;
  margin-top: 12px;
}
.loading-space,
.directory :deep(.n-empty) {
  padding-block: 28px;
}
@container (max-width: 650px) {
  :deep(.record) {
    grid-template-columns: minmax(0, 1fr);
    gap: 6px;
  }
  .directory :deep(.n-button) {
    min-height: 40px;
  }
}
</style>
