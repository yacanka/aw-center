<template>
  <PageJobStatus
    v-if="job.status !== 'awaiting_confirmation'"
    :job="job"
    :cancelling="cancelling"
    :downloading="downloading"
    download-label="Download DOCX"
    @open="$emit('open')"
    @cancel="$emit('cancel')"
    @download="$emit('download')"
  />
</template>

<script setup lang="ts">
import PageJobStatus from '@/features/jobs/components/PageJobStatus.vue'
import type { Job } from '@/features/jobs/api/jobs'

defineProps<{
  job: Job
  cancelling: boolean
  downloading: boolean
}>()
defineEmits<{ cancel: []; open: []; download: [] }>()
</script>
