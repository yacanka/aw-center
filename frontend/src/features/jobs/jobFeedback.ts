import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import type { Job } from './api/jobs'
import type { JobResultSummary } from './api/jobSummaries'

const labels: Record<string, [string, string]> = {
  attention: ['Jobs needing attention', 'Müdahale bekleyen işler'],
  awaiting_confirmation: ['Waiting for confirmation', 'Onay bekliyor'],
  queued: ['Queued', 'Sırada'],
  running: ['Running', 'Çalışıyor'],
  cancel_requested: ['Cancellation requested', 'İptal istendi'],
  cancelled: ['Cancelled', 'İptal edildi'],
  succeeded: ['Completed', 'Tamamlandı'],
  failed: ['Failed', 'Tamamlanamadı'],
  reconciliation_required: ['reconciliation required', 'Sonucu kontrol edin'],
  'failed,reconciliation_required': [
    'Failure and verification history',
    'Hata ve doğrulama geçmişi'
  ],
  'running,cancel_requested': ['In progress', 'Devam ediyor']
}

export function jobStatusLabel(status: string) {
  const label = labels[status]
  return label ? errorText(...label) : status.replaceAll('_', ' ')
}

function failureMessage(job: Job) {
  if (job.status === 'reconciliation_required') {
    return formatApiErrorFeedback({
      code: 'RECONCILIATION_REQUIRED',
      detail: job.message || 'The external service did not confirm the result.',
      recovery_hint:
        job.recovery_hint || 'Check the target system before submitting another change.'
    })
  }
  return formatApiErrorFeedback({
    detail: job.message || jobStatusLabel(job.status),
    code: job.error_code || 'JOB_FAILED',
    recovery_hint: job.recovery_hint
  })
}

export function jobFeedback(job: Job) {
  const feedback = failureMessage(job)
  if (job.kind !== 'dcc.create_jira_subtasks' || !job.result_summary) return feedback
  const {
    confirmed_count: confirmed,
    failed_count: failed,
    uncertain_count: uncertain
  } = job.result_summary
  if (
    ![confirmed, failed, uncertain].every(
      (value) => typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
    )
  )
    return feedback
  const counts = errorText(
    `This attempt · Confirmed: ${confirmed} · Rejected: ${failed} · Unconfirmed: ${uncertain}`,
    `Bu denemede doğrulanan: ${confirmed} · Reddedilen: ${failed} · Sonucu belirsiz: ${uncertain}`
  )
  const message = typeof feedback === 'string' ? feedback : feedback.detail
  return {
    detail: `${message}\n${counts}`,
    hint: typeof feedback === 'string' ? '' : feedback.hint
  }
}

export function coverWarning(summary: JobResultSummary) {
  if (
    summary?.type !== 'cover_pages' ||
    !summary.warning_count ||
    !Number.isSafeInteger(summary.created_count) ||
    !Number.isSafeInteger(summary.skipped_count)
  )
    return ''
  return errorText(
    `${summary.created_count} cover pages created. ${summary.skipped_count} rows skipped. Check the missing values before generating the remaining pages.`,
    `${summary.created_count} kapak oluşturuldu. ${summary.skipped_count} satır atlandı. Kalan kapakları oluşturmadan önce eksik bilgileri kontrol edin.`
  )
}

export function jobAccessLost(error: unknown) {
  const status = (error as { response?: { status?: number } } | null)?.response?.status
  return status === 401 || status === 403 || status === 404
}
