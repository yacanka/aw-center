<script setup lang="ts">
import { ref, watch } from 'vue'
import type { ICompDoc, ICompDocActivity } from '@/features/compliance/models/compdocs'
import { fetchCompdocActivity } from '@/features/compliance/api/compdocLifecycle'
import { isoToTurkishDateTime } from '@/shared/utils/time'
import { formatApiError } from '@/shared/api/apiError'

const props = defineProps<{
  show: boolean
  project: string
  document: ICompDoc
}>()
const activity = ref<ICompDocActivity[]>([])
const loading = ref(false)
const nextCursor = ref<string | null>(null)
const hasMore = ref(true)
let loadSequence = 0

watch(
  () => [props.show, props.project, props.document.id, props.document.version],
  ([show]) => {
    loadSequence += 1
    loading.value = false
    activity.value = []
    nextCursor.value = null
    hasMore.value = true
    if (show) void loadActivity()
  },
  { immediate: true }
)

async function loadActivity() {
  if (!props.document.id || !hasMore.value || loading.value) return
  const cursor = nextCursor.value
  const sequence = ++loadSequence
  const documentId = props.document.id
  const project = props.project
  loading.value = true
  try {
    const loaded = await fetchCompdocActivity(project, documentId, cursor)
    if (sequence === loadSequence) {
      activity.value.push(...loaded.results)
      nextCursor.value = loaded.nextCursor
      hasMore.value = Boolean(loaded.nextCursor)
    }
  } catch (error) {
    if (sequence === loadSequence) window.$message.error(formatApiError(error))
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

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
