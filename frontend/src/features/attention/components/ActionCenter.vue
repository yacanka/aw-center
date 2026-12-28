<template>
  <n-card class="action-center" size="small">
    <template #header>
      <n-flex align="center">
        <span>{{ errorText('Needs attention', 'İncelenecekler') }}</span>
        <n-tag v-if="summary.critical" size="small" type="error">
          {{ summary.critical }} {{ errorText('critical', 'kritik') }}
        </n-tag>
        <n-tag v-if="summary.warning" size="small" type="warning">
          {{ summary.warning }} {{ errorText('warning', 'uyarı') }}
        </n-tag>
      </n-flex>
    </template>
    <template #header-extra>
      <n-button quaternary size="small" :loading="loading" @click="loadItems">{{
        errorText('Refresh', 'Yenile')
      }}</n-button>
    </template>

    <n-button
      size="small"
      secondary
      @click="router.push({ name: 'jobs', query: { status: 'attention' } })"
    >
      {{ errorText('Jobs needing attention', 'Müdahale bekleyen işler') }}
    </n-button>
    <n-alert v-if="errorMessage" type="error" :bordered="false">
      <ErrorMessage :message="errorMessage" />
    </n-alert>
    <n-skeleton v-else-if="loading && !items.length" text :repeat="3" />
    <n-alert v-else-if="!items.length" type="success" :bordered="false">
      {{
        errorText(
          'No recent workflow needs intervention.',
          'Son işlemlerde müdahale gerektiren bir durum yok.'
        )
      }}
    </n-alert>
    <n-list v-else hoverable clickable>
      <n-list-item
        v-for="item in items"
        :key="item.id"
        :data-attention-job="item.kind === 'job' ? item.id.slice(4) : undefined"
        @click="openItem(item)"
      >
        <n-thing :title="item.title" :description="item.kind === 'job' ? undefined : item.detail">
          <template #header-extra>
            <n-tag size="small" :type="item.severity === 'critical' ? 'error' : 'warning'">
              {{ errorText(attentionLabels[item.kind], turkishLabels[item.kind]) }}
            </n-tag>
          </template>
          <n-space vertical size="small">
            <ErrorMessage
              v-if="item.kind === 'job'"
              :message="
                formatApiErrorFeedback({
                  detail: item.detail,
                  code: item.code || 'JOB_FAILED',
                  recovery_hint: item.guidance
                })
              "
            />
            <n-text v-else>{{ item.guidance }}</n-text>
            <n-text depth="3">
              {{
                item.due_at
                  ? `${errorText('Due', 'Son tarih')} ${formatDate(item.due_at)}`
                  : formatDate(item.occurred_at)
              }}
            </n-text>
          </n-space>
          <template #action>
            <n-flex>
              <n-button size="small" type="primary" @click.stop="openItem(item)">
                {{ item.action_label }}
              </n-button>
              <n-button
                v-if="item.kind === 'compliance_overdue' && item.mail_target"
                size="small"
                secondary
                @click.stop="mailTarget = item.mail_target"
              >
                E-posta hazırla
              </n-button>
              <n-button
                size="small"
                secondary
                :loading="activeDecision === item.id"
                @click.stop="decide(item, 'snooze')"
              >
                {{ errorText('Snooze 24h', '24 saat ertele') }}
              </n-button>
              <n-button size="small" quaternary @click.stop="confirmDismiss(item)">
                {{ errorText('Dismiss', 'Gizle') }}
              </n-button>
            </n-flex>
          </template>
        </n-thing>
      </n-list-item>
    </n-list>
  </n-card>
  <CompDocMailDraft v-if="mailTarget" :target="mailTarget" @close="mailTarget = undefined" />
</template>

<script setup lang="ts">
import { showErrorMessage } from '@/shared/services/notify'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { useFollowMonitor } from '@/features/compliance/composables/useFollowMonitor'
import CompDocMailDraft from '@/features/compliance/components/CompDocMailDraft.vue'
import type { MailTarget } from '@/features/compliance/api/mailDraft'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { errorText, usesTurkishErrors } from '@/shared/api/errorLanguage'
import { useJobAttentionVersion } from '../composables/useJobAttention'
import { localizeAttention, turkishLabels } from '../localizeAttention'
import {
  attentionLabels,
  fetchActionCenter,
  updateAttentionDecision,
  type AttentionDecisionAction,
  type AttentionItem,
  type AttentionSummary
} from '@/features/attention/api/actionCenter'

const router = useRouter()
const emit = defineEmits<{
  summary: [value: AttentionSummary]
  single: [value: AttentionItem | undefined]
}>()
const monitor = useFollowMonitor()
const changes = useJobAttentionVersion()
let request = 0
const source = ref<AttentionItem[]>([])
const items = computed(() =>
  usesTurkishErrors() ? source.value.map(localizeAttention) : source.value
)
const summary = ref<AttentionSummary>({ total: 0, critical: 0, warning: 0 })
const loading = ref(false)
const errorMessage = ref<ErrorFeedback>('')
const activeDecision = ref('')
const mailTarget = ref<MailTarget>()

watch(
  [items, summary],
  () =>
    emit(
      'single',
      summary.value.total === 1 && items.value.length === 1 ? items.value[0] : undefined
    ),
  { deep: true }
)
watch(summary, (value) => emit('summary', value), { deep: true })
onMounted(loadItems)
if (monitor) watch(monitor.attentionVersion, loadItems)
if (changes) watch(changes, loadItems)

async function loadItems(): Promise<void> {
  const current = ++request
  loading.value = true
  try {
    const response = await fetchActionCenter()
    if (current !== request) return
    source.value = response.items
    summary.value = response.summary
    errorMessage.value = ''
  } catch (error) {
    if (current !== request) return
    source.value = []
    summary.value = { total: 0, critical: 0, warning: 0 }
    errorMessage.value = formatApiErrorFeedback(error)
  } finally {
    if (current === request) loading.value = false
  }
}

async function openItem(item: AttentionItem): Promise<void> {
  await router.push(item.action_path)
}

async function decide(item: AttentionItem, action: AttentionDecisionAction): Promise<void> {
  if (activeDecision.value) return
  activeDecision.value = item.id
  try {
    await updateAttentionDecision(item.id, action)
    removeItem(item)
    window.$message.success(
      action === 'snooze'
        ? errorText('Snoozed for 24 hours.', '24 saat ertelendi.')
        : errorText('Item dismissed.', 'Kayıt gizlendi.')
    )
    await loadItems()
  } catch (error) {
    showErrorMessage(formatApiErrorFeedback(error))
  } finally {
    activeDecision.value = ''
  }
}

function confirmDismiss(item: AttentionItem): void {
  window.$dialog.warning({
    title: errorText('Dismiss attention item', 'Kaydı gizle'),
    content: errorText(
      'Hide this item from your Action Center? The underlying record will not change.',
      'Bu öğe listeden gizlensin mi? Asıl kayıt korunacak.'
    ),
    positiveText: errorText('Dismiss', 'Gizle'),
    negativeText: errorText('Keep', 'Vazgeç'),
    onPositiveClick: () => decide(item, 'dismiss')
  })
}

function removeItem(item: AttentionItem): void {
  source.value = source.value.filter((candidate) => candidate.id !== item.id)
  summary.value.total = Math.max(summary.value.total - 1, 0)
  summary.value[item.severity] = Math.max(summary.value[item.severity] - 1, 0)
}

function formatDate(value: string): string {
  return formatTurkishDateTime(value)
}
</script>

<style scoped>
.action-center {
  margin-bottom: 16px;
}
</style>
