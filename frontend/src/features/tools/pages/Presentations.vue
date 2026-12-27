<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { ref, watch } from 'vue'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import PptUploader from '@/features/tools/components/presentations/PptUploader.vue'
import PptList from '@/features/tools/components/presentations/PptList.vue'
import PptCarousel from '@/features/tools/components/presentations/PptCarousel.vue'
import PageJobStatus from '@/features/jobs/components/PageJobStatus.vue'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import { isActiveJobStatus, type Job } from '@/features/jobs/api/jobs'
import { providePresentationController } from '@/features/tools/composables/presentationController'

const controller = providePresentationController()
const selectedId = ref<string | null>(null)
const selectedTitle = ref<string>('')
const showUpload = ref(false)
const refreshedJobs = new Set<string>()
const {
  active,
  cancel,
  cancelling,
  download,
  downloading,
  errorMessage,
  job,
  openJobCenter,
  setJob
} = usePageJob('presentation_job')

function onSelect(p: { id: string; title: string }) {
  selectedId.value = p.id
  selectedTitle.value = p.title
}

function onQueued(queuedJob: Job): void {
  showUpload.value = false
  setJob(queuedJob)
  void refreshGallery()
}

function onRemoved(id: string): void {
  if (selectedId.value === id) selectedId.value = null
}

watch(
  () => job.value,
  async (currentJob) => {
    if (!currentJob || isActiveJobStatus(currentJob.status) || refreshedJobs.has(currentJob.id)) {
      return
    }
    refreshedJobs.add(currentJob.id)
    await refreshGallery()
  }
)

async function refreshGallery(): Promise<void> {
  try {
    await controller.fetchPresentations()
  } catch (cause) {
    errorMessage.value = formatApiErrorFeedback(cause)
  }
}
</script>

<template>
  <section class="gallery">
    <header>
      <div>
        <h1>PowerPoint Gallery</h1>
        <n-text depth="3">Browse your presentations and review their slides.</n-text>
      </div>
      <n-button type="primary" @click="showUpload = true">Upload presentation</n-button>
    </header>
    <n-alert v-if="errorMessage" type="error" closable @close="errorMessage = ''">
      <ErrorMessage :message="errorMessage" />
    </n-alert>
    <PageJobStatus
      :job="job"
      :cancelling="cancelling"
      :downloading="downloading"
      @cancel="cancel"
      @download="download"
      @open="openJobCenter"
    />
    <PptList
      :conversion-active="active"
      @select="onSelect"
      @queued="onQueued"
      @removed="onRemoved"
    />
    <n-modal
      v-model:show="showUpload"
      preset="card"
      title="Upload presentation"
      class="app-modal app-modal--small"
    >
      <PptUploader @queued="onQueued" />
    </n-modal>
    <n-modal
      :show="!!selectedId"
      preset="card"
      :title="selectedTitle"
      class="app-modal gallery-preview"
      @update:show="
        (show: boolean) => {
          if (!show) selectedId = null
        }
      "
    >
      <PptCarousel
        v-if="selectedId"
        :key="selectedId"
        :presentation-id="selectedId"
        :title="selectedTitle"
        @changed="refreshGallery"
      />
    </n-modal>
  </section>
</template>
<style scoped>
.gallery {
  display: grid;
  gap: 1.25rem;
  min-width: 0;
}
header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 1rem;
}
h1 {
  margin: 0;
  font-size: clamp(1.6rem, 3vw, 2.25rem);
  line-height: 1.2;
}
:global(.n-card.gallery-preview) {
  width: min(64rem, calc(100% - 2rem));
}
</style>
