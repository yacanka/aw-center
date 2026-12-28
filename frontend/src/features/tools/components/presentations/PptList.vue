<script setup lang="ts">
import { showErrorMessage } from '@/shared/services/notify'
import { errorText } from '@/shared/api/errorLanguage'
import { getApiErrorCode } from '@/shared/api/apiError'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { createUuid } from '@/shared/utils/uuid'
import { onMounted, ref } from 'vue'
import { useMessage, useThemeVars } from 'naive-ui'
import { useRouter } from 'vue-router'
import { SlideMultiple24Regular } from '@vicons/fluent'
import { usePresentationController } from '@/features/tools/composables/presentationController'
import type { PresentationSummary } from '@/features/tools/models/presentation'
import type { Job } from '@/features/jobs/api/jobs'
import { formatTurkishDate } from '@/shared/utils/time'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'

const emit = defineEmits<{
  select: [presentation: PresentationSummary]
  queued: [job: Job]
  removed: [id: string]
}>()
defineProps<{ conversionActive: boolean }>()
const theme = useThemeVars()
const msg = useMessage()
const router = useRouter()
const controller = usePresentationController()
const { presentations, page, count, pageSize } = controller
const statusLabels = {
  ready: 'Ready',
  pending: 'Queued',
  converting: 'Rendering',
  failed: 'Failed'
}
const reconvertAttempts = new Map<string, string>()
const busy = ref(new Set<string>())
const loading = ref(true)
const error = ref<ErrorFeedback>('')
const missingCovers = ref(new Set<string>())

async function fetchList(nextPage = page.value) {
  loading.value = true
  error.value = ''
  try {
    await controller.fetchPresentations(nextPage)
  } catch (cause) {
    error.value = formatApiErrorFeedback(cause)
  } finally {
    loading.value = false
  }
}

async function remove(id: string) {
  if (busy.value.has(id)) return
  busy.value.add(id)
  try {
    await controller.removePresentation(id)
    emit('removed', id)
    msg.success('Presentation deleted.')
  } catch (cause) {
    showErrorMessage(formatApiErrorFeedback(cause), msg)
  } finally {
    busy.value.delete(id)
  }
}

async function reconvert(id: string) {
  if (busy.value.has(id)) return
  busy.value.add(id)
  const key = reconvertAttempts.get(id) || createUuid()
  reconvertAttempts.set(id, key)
  try {
    const job = await controller.reconvertPresentation(id, key)
    reconvertAttempts.delete(id)
    emit('queued', job)
    msg.success('Conversion queued.')
  } catch (cause) {
    const code = getApiErrorCode(cause)
    if (code === 'PRESENTATION_JOB_ACTIVE' || code === 'PRESENTATION_JOB_REPLACED') {
      try {
        const current = await controller.currentConversion(id)
        if (current) {
          reconvertAttempts.delete(id)
          msg.info(
            errorText(
              'A conversion already exists. Open it to check progress.',
              'Dönüştürme işi zaten var. İlerlemeyi görmek için açın.'
            )
          )
        } else await fetchList()
      } catch (refreshFailure) {
        error.value = formatApiErrorFeedback(refreshFailure)
      }
    } else showErrorMessage(formatApiErrorFeedback(cause), msg)
  } finally {
    busy.value.delete(id)
  }
}

function confirmDelete(deck: PresentationSummary) {
  window.$dialog.warning({
    title: 'Delete presentation?',
    content: `Delete “${deck.title}” and its slides?`,
    positiveText: 'Delete presentation',
    negativeText: 'Cancel',
    onPositiveClick: () => remove(deck.id)
  })
}

onMounted(() => fetchList())
</script>
<template>
  <section aria-label="Presentation library">
    <n-alert v-if="error" type="error">
      <ErrorMessage :message="error" /> <n-button text @click="fetchList()">Retry</n-button>
    </n-alert>
    <n-spin :show="loading">
      <div v-if="presentations.length" class="decks">
        <n-card v-for="deck in presentations" :key="deck.id" size="small">
          <template #cover>
            <button
              class="cover"
              type="button"
              :disabled="deck.status !== 'ready'"
              :aria-label="'Open ' + deck.title"
              @click="emit('select', deck)"
            >
              <img
                v-if="deck.cover_url && !missingCovers.has(deck.cover_url)"
                :src="deck.cover_url"
                alt=""
                loading="lazy"
                @error="missingCovers.add(deck.cover_url)"
              />
              <n-icon v-else size="40"><SlideMultiple24Regular /></n-icon>
            </button>
          </template>
          <h2>{{ deck.title }}</h2>
          <n-flex align="center" :size="8">
            <n-tag
              size="small"
              :type="
                deck.status === 'failed' ? 'error' : deck.status === 'ready' ? 'success' : 'info'
              "
              >{{ statusLabels[deck.status] }}</n-tag
            >
            <n-text v-if="deck.status === 'ready'" depth="3"
              >{{ deck.slide_count }} {{ deck.slide_count === 1 ? 'slide' : 'slides' }}</n-text
            >
            <n-text depth="3">{{ formatTurkishDate(deck.created_at) }}</n-text>
          </n-flex>
          <template #action>
            <n-flex align="center" justify="space-between">
              <n-button v-if="deck.status === 'ready'" secondary @click="emit('select', deck)"
                >View slides</n-button
              >
              <n-button
                v-else-if="deck.conversion_job_id"
                secondary
                @click="router.push({ name: 'jobs', query: { job: deck.conversion_job_id } })"
                >{{ errorText('Open conversion', 'Dönüştürmeyi aç') }}</n-button
              >
              <n-dropdown
                trigger="click"
                :options="[
                  { label: 'Render again', key: 'render' },
                  { label: 'Delete presentation', key: 'delete' }
                ]"
                @select="
                  (key: string) => (key === 'render' ? reconvert(deck.id) : confirmDelete(deck))
                "
              >
                <n-button
                  quaternary
                  :aria-label="'Actions for ' + deck.title"
                  :disabled="
                    conversionActive ||
                    busy.has(deck.id) ||
                    ['pending', 'converting'].includes(deck.status)
                  "
                  >Actions</n-button
                >
              </n-dropdown>
            </n-flex>
          </template>
        </n-card>
      </div>
      <n-empty
        v-else-if="!loading && !error"
        description="Upload a PowerPoint presentation to start your gallery."
      />
    </n-spin>
    <n-pagination
      v-if="count > pageSize"
      :page="page"
      :page-size="pageSize"
      :item-count="count"
      :page-slot="3"
      :disabled="loading"
      @update:page="fetchList"
    />
  </section>
</template>
<style scoped>
.decks {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 17rem), 1fr));
  gap: 1rem;
}
.cover {
  display: grid;
  place-items: center;
  width: 100%;
  aspect-ratio: 16/9;
  padding: 0;
  border: 0;
  background: v-bind('theme.actionColor');
  color: v-bind('theme.textColor3');
  cursor: pointer;
}
.cover:disabled {
  cursor: default;
}
.cover:focus-visible {
  outline: 3px solid v-bind('theme.primaryColor');
  outline-offset: -3px;
}
.cover img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  min-height: 0;
}
h2 {
  font-size: 1.1rem;
  line-height: 1.4;
  overflow-wrap: anywhere;
  margin: 0 0 0.5rem;
}
.n-pagination {
  margin-block-start: 1rem;
}
</style>
