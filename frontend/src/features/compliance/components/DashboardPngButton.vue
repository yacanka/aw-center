<script setup lang="ts">
import { inject } from 'vue'
import { ArrowDownload20Regular } from '@vicons/fluent'
import { openPngDialog, type DashboardCard } from '../models/dashboardPng'

const props = defineProps<{ card: DashboardCard; title: string }>()
const open = inject(openPngDialog, null)

function download(event: MouseEvent) {
  const element = (event.currentTarget as HTMLElement).closest<HTMLElement>('.n-card')
  if (element) open?.(props.card, props.title, element)
}
</script>

<template>
  <n-button
    v-if="open"
    class="png-download"
    :data-chart="card"
    quaternary
    circle
    size="small"
    :aria-label="`${title} kartını PNG olarak indir`"
    title="PNG olarak indir"
    @click="download"
  >
    <template #icon><n-icon :component="ArrowDownload20Regular" /></template>
  </n-button>
</template>
