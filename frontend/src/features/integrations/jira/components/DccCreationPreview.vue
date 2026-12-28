<template>
  <n-card
    v-if="job.status === 'awaiting_confirmation'"
    :title="errorText('Document preview', 'Belge önizlemesi')"
    embedded
  >
    <n-space vertical size="large">
      <n-alert type="success" :bordered="false">
        {{
          errorText(
            'The registered template successfully rendered this exact captured JIRA snapshot.',
            'Kayıtlı şablon bu JIRA bilgileriyle doğrulandı.'
          )
        }}
      </n-alert>
      <n-card :title="errorText('DCC readiness', 'DCC kontrolleri')" size="small">
        <n-space vertical>
          <n-progress
            type="line"
            :percentage="readinessScore"
            :status="readinessProgressStatus"
            indicator-placement="inside"
          />
          <n-alert :type="readinessAlertType" :bordered="false">
            <template #header>{{ readinessTitle }}</template>
            {{
              requiresAcknowledgement
                ? errorText(
                    'Review the warnings before queueing this snapshot.',
                    'Belgeyi oluşturmadan önce uyarıları gözden geçirin.'
                  )
                : errorText('This snapshot is ready to queue.', 'Belge sıraya alınabilir.')
            }}
          </n-alert>
          <n-list bordered>
            <n-list-item v-for="check in readinessChecks" :key="check.code">
              <n-space vertical size="small">
                <n-flex align="center">
                  <n-tag size="small" :type="checkTagType(check.status)">
                    {{
                      errorText(
                        check.status,
                        check.status === 'success'
                          ? 'Başarılı'
                          : check.status === 'warning'
                            ? 'Uyarı'
                            : 'Bilgi'
                      )
                    }}
                  </n-tag>
                  <n-text strong>{{ check.title }}</n-text>
                </n-flex>
                <n-text>
                  <ErrorMessage
                    :message="
                      errorFeedback(
                        check.detail,
                        check.status === 'success' ? undefined : check.recovery_hint
                      )
                    "
                  />
                </n-text>
              </n-space>
            </n-list-item>
          </n-list>
        </n-space>
      </n-card>
      <n-descriptions :column="isNarrow ? 1 : 2" bordered size="small" label-placement="top">
        <n-descriptions-item :label="errorText('JIRA task', 'JIRA görevi')">{{
          summary.issue_key
        }}</n-descriptions-item>
        <n-descriptions-item :label="errorText('Project', 'Proje')">{{
          summary.project
        }}</n-descriptions-item>
        <n-descriptions-item :label="errorText('Output', 'Çıktı')">
          <span class="app-long-content">{{ summary.output_name }}</span>
        </n-descriptions-item>
        <n-descriptions-item :label="errorText('Panel subtasks', 'Panel alt görevleri')">
          {{ summary.panel_count ?? 0 }}
        </n-descriptions-item>
        <n-descriptions-item :label="errorText('Source updated', 'Kaynağın güncellenme zamanı')">
          {{
            summary.source_updated_at
              ? formatTurkishDateTime(summary.source_updated_at, true)
              : errorText('Unavailable', 'Bilinmiyor')
          }}
        </n-descriptions-item>
        <n-descriptions-item :label="errorText('Confirmation expires', 'Son onay zamanı')">
          {{ expirationLabel }}
        </n-descriptions-item>
      </n-descriptions>
      <n-checkbox v-if="requiresAcknowledgement" v-model:checked="warningsAcknowledged">
        {{
          errorText(
            'I reviewed every readiness warning and accept this exact snapshot.',
            'Tüm uyarıları inceledim ve bu önizlemeyi onaylıyorum.'
          )
        }}
      </n-checkbox>
      <n-space justify="end">
        <n-button
          type="primary"
          :loading="confirming"
          :disabled="requiresAcknowledgement && !warningsAcknowledged"
          class="confirm-action"
          @click="confirmSnapshot"
        >
          {{ errorText('Confirm, generate and download', 'Onayla, oluştur ve indir') }}
        </n-button>
      </n-space>
    </n-space>
  </n-card>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { errorFeedback } from '@/shared/api/apiError'
import { errorText, usesTurkishErrors } from '@/shared/api/errorLanguage'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { computed, ref, watch } from 'vue'
import type { Job } from '@/features/jobs/api/jobs'
import type { DccReadinessCheck } from '@/features/jobs/api/jobSummaries'
import { useMediaQuery } from '@/shared/composables/mediaQuery'

const props = defineProps<{ job: Job; confirming: boolean }>()
const isNarrow = useMediaQuery('(max-width: 640px)')
const emit = defineEmits<{
  confirm: [warningCodes: string[]]
}>()

const summary = computed(() => props.job.result_summary)
const warningsAcknowledged = ref(false)
const readinessScore = computed(() => summary.value.readiness_score ?? 0)
const readinessChecks = computed(() => {
  const checks = summary.value.readiness_checks || []
  return usesTurkishErrors() ? checks.map(turkishCheck) : checks
})
const warningCodes = computed(() => summary.value.readiness_warning_codes || [])
const requiresAcknowledgement = computed(
  () => summary.value.requires_readiness_acknowledgement === true
)
const readinessTitle = computed(() =>
  requiresAcknowledgement.value
    ? errorText('Human review required', 'İncelemeniz gerekiyor')
    : errorText('Ready for confirmation', 'Onaya hazır')
)
const readinessAlertType = computed(() => (requiresAcknowledgement.value ? 'warning' : 'success'))
const readinessProgressStatus = computed(() =>
  requiresAcknowledgement.value ? 'warning' : 'success'
)
const expirationLabel = computed(() => {
  if (!props.job.confirmation_expires_at) return errorText('Unavailable', 'Bilinmiyor')
  return formatTurkishDateTime(props.job.confirmation_expires_at, true)
})

watch(
  () => props.job.id,
  () => (warningsAcknowledged.value = false)
)

function confirmSnapshot(): void {
  if (requiresAcknowledgement.value && !warningsAcknowledged.value) return
  emit('confirm', requiresAcknowledgement.value ? warningCodes.value : [])
}

function turkishCheck(check: DccReadinessCheck): DccReadinessCheck {
  const warning = check.status === 'warning'
  if (check.code === 'DCC_PANEL_COVERAGE')
    return {
      ...check,
      title: 'Panel alt görevleri',
      detail: warning ? 'Panel alt görevi bulunamadı.' : 'Panel alt görevleri alındı.',
      recovery_hint:
        'DCC yalnızca ana görevle oluşturulacaksa onaylayın. Aksi durumda JIRA’da alt görevleri ekleyip önizlemeyi yenileyin.'
    }
  if (check.code === 'DCC_SOURCE_FIELDS') {
    const missing = summary.value.missing_recommended_fields || []
    return {
      ...check,
      title: 'Önerilen JIRA alanları',
      detail: warning
        ? `Bazı önerilen alanlar boş. ${missing.join(', ')}`.trim()
        : 'Önerilen tüm alanlar dolu.',
      recovery_hint:
        'JIRA’da bilgileri tamamlayıp önizlemeyi yenileyin veya eksiklerle devam etmeyi onaylayın.'
    }
  }
  if (check.code === 'DCC_TEMPLATE_READY' && check.status === 'success')
    return {
      ...check,
      title: 'Şablon kontrolü',
      detail: 'Şablon bu görev için kullanılabilir.'
    }
  return check
}

function checkTagType(status: DccReadinessCheck['status']): 'success' | 'warning' | 'info' {
  if (status === 'success') return 'success'
  return status === 'warning' ? 'warning' : 'info'
}
</script>

<style scoped>
.confirm-action {
  max-width: 100%;
  min-height: 34px;
  height: auto;
  padding-block: 8px;
}
.confirm-action :deep(.n-button__content) {
  white-space: normal;
  line-height: 1.3;
}
</style>
