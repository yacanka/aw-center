<script setup lang="ts">
import { ref } from 'vue'
import type { ICompDoc, ICompDocActivity } from '@/features/compliance/models/compdocs'
import { fetchCompdocActivity } from '@/features/compliance/api/compdocLifecycle'
import { isoToTurkishDateTime } from '@/shared/utils/time'
import { useDocumentPanel } from '../composables/useDocumentPanel'

const props = defineProps<{
  show: boolean
  project: string
  document: ICompDoc
}>()
const activity = ref<ICompDocActivity[]>([])
const nextCursor = ref<string | null>(null)
const hasMore = ref(true)
const { busy: loading, reload: loadActivity } = useDocumentPanel(props, {
  reset() {
    activity.value = []
    nextCursor.value = null
    hasMore.value = true
  },
  async load({ project, documentId, isCurrent }) {
    if (!hasMore.value) return
    const loaded = await fetchCompdocActivity(project, documentId, nextCursor.value)
    if (!isCurrent()) return
    activity.value.push(...loaded.results)
    nextCursor.value = loaded.nextCursor
    hasMore.value = Boolean(loaded.nextCursor)
  }
})

function activityContent(item: ICompDocActivity): string {
  if (item.type === 'workflow') {
    const transitionLabel = `${item.previous_status || 'Unknown'} → ${item.status}`
    return item.reason ? `${transitionLabel}: ${item.reason}` : transitionLabel
  }
  if (item.type === 'history') {
    return item.reason || `Document ${String(item.status || 'updated').toLowerCase()}`
  }
  return `${item.type}: ${item.status}${item.reason ? ` — ${item.reason}` : ''}`
}
</script>

<template>
  <section class="workspace-section">
    <n-spin :show="loading">
      <n-timeline v-if="activity.length">
        <n-timeline-item
          v-for="(item, index) in activity"
          :key="`${item.occurred_at}-${index}`"
          :title="item.actor || 'System'"
          :content="activityContent(item)"
          :time="isoToTurkishDateTime(item.occurred_at)"
        />
      </n-timeline>
      <n-empty v-else-if="!loading" description="No recorded activity." size="small" />
      <n-button v-if="hasMore && !loading" size="small" @click="loadActivity">{{
        activity.length ? 'Load older activity' : 'Retry'
      }}</n-button>
    </n-spin>
  </section>
</template>
