<script setup lang="ts">
import { NH1, NPageHeader } from 'naive-ui'

defineProps<{ title?: string }>()
</script>

<template>
  <header class="certification-page-heading">
    <NPageHeader>
      <template v-if="title" #title>
        <NH1>{{ title }}</NH1>
        <span v-if="$slots['title-extra']" class="certification-heading-extra">
          <slot name="title-extra" />
        </span>
      </template>
      <template #extra>
        <n-flex align="center" :size="8" class="certification-heading-actions">
          <slot />
        </n-flex>
      </template>
    </NPageHeader>
  </header>
</template>

<style scoped>
.certification-page-heading {
  margin-block-end: 16px;
}
.certification-page-heading :deep(.n-page-header) {
  flex-wrap: wrap;
  gap: 12px;
}
.certification-page-heading :deep(.n-page-header__main) {
  min-width: 0;
  max-width: 100%;
}
.certification-page-heading :deep(.n-page-header__title) {
  min-width: 0;
  margin: 0;
}
.certification-page-heading :deep(h1) {
  display: inline;
  margin: 0;
  vertical-align: middle;
  overflow-wrap: anywhere;
}
.certification-heading-extra {
  margin-inline-start: 8px;
  vertical-align: middle;
}
@media (max-width: 640px) {
  .certification-page-heading :deep(h1) {
    font-size: clamp(1.375rem, 5vw, 1.75rem);
  }
  .certification-page-heading :deep(.n-page-header__extra) {
    flex-basis: 100%;
    min-width: 0;
  }
  .certification-heading-actions :deep(.n-button) {
    min-height: 44px;
    padding-inline: 10px;
  }
}
</style>
