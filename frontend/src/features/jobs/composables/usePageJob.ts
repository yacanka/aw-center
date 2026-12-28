import { computed, onBeforeUnmount, onMounted, ref, type Ref } from 'vue'
import {
  useRoute,
  useRouter,
  type LocationQueryRaw,
  type RouteLocationNormalizedLoaded,
  type Router
} from 'vue-router'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { readWithRetry } from '@/shared/api/readWithRetry'
import { errorText } from '@/shared/api/errorLanguage'
import { jobAccessLost } from '../jobFeedback'
import {
  cancelJob,
  downloadJob,
  fetchJob,
  isActiveJobStatus,
  type Job
} from '@/features/jobs/api/jobs'

import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { usePolling } from '@/shared/composables/usePolling'

class PageJobMonitor {
  readonly job = ref<Job | null>(null)
  readonly errorMessage = ref<ErrorFeedback>('')
  readonly cancelling = ref(false)
  readonly downloading = ref(false)
  readonly active = computed(() => isActiveJobStatus(this.job.value?.status))
  private readonly requests = useLatestRequest()
  private readonly downloads = useLatestRequest()
  private readonly polling = usePolling(() => this.refresh())
  private pendingAction?: Ref<boolean>
  private read?: AbortController
  private disposed = false
  // Ephemeral intent, never inferred from the URL, stored job or polling response.
  private downloadId?: string
  private navigation?: ReturnType<Router['replace']>

  constructor(
    private readonly queryKey: string,
    private readonly route: RouteLocationNormalizedLoaded,
    private readonly router: Router,
    private readonly autoDownload: boolean
  ) {}

  readonly restore = async (): Promise<void> => {
    const jobId = this.route.query[this.queryKey]
    if (typeof jobId === 'string') await this.refresh(jobId, true)
  }

  readonly refresh = async (jobId = this.job.value?.id, clearError = false): Promise<void> => {
    if (!jobId || this.disposed || this.pendingAction) return
    this.polling.stop()
    const current = this.requests.begin()
    this.read?.abort()
    this.read = new AbortController()
    try {
      const next = await readWithRetry((signal) => fetchJob(jobId, signal), this.read.signal)
      if (!current()) return
      this.setJob(next, false)
      // An automatic poll of the previous job cannot resolve a failed submission.
      if (clearError) this.errorMessage.value = ''
    } catch (error) {
      if (!current()) return
      if (jobAccessLost(error)) this.reset()
      this.errorMessage.value = formatApiErrorFeedback(error)
    }
  }

  readonly setJob = (
    nextJob: Job,
    updateUrl = true,
    downloadOnSuccess = this.autoDownload
  ): void => {
    if (this.disposed) return
    this.invalidateRequests()
    if (updateUrl || this.job.value?.id !== nextJob.id) {
      this.downloadId = updateUrl && downloadOnSuccess ? nextJob.id : undefined
      this.downloads.invalidate()
      this.cancelling.value = false
      this.downloading.value = false
    }
    this.job.value = nextJob
    if (updateUrl) {
      this.navigation = this.router.replace({
        query: { ...this.route.query, [this.queryKey]: nextJob.id }
      })
    }
    this.polling.schedule(this.active.value)
    if (this.downloadId !== nextJob.id || ['queued', 'running'].includes(nextJob.status)) return
    this.downloadId = undefined
    if (nextJob.status === 'succeeded' && nextJob.download_url)
      void this.downloadAfterNavigation(nextJob.id)
  }

  /** A fast result may arrive before the session guard finishes replacing the job URL. */
  private async downloadAfterNavigation(id: string) {
    const current = this.downloads.capture()
    try {
      const navigation = this.navigation
      if (navigation) {
        await navigation
        // Confirming a DCC preview retains the same ID and can be a duplicate navigation.
        if (this.route.query[this.queryKey] !== id) return
      }
      if (current() && this.job.value?.id === id) await this.download()
    } catch (error) {
      if (current()) this.errorMessage.value = formatApiErrorFeedback(error)
    }
  }

  /** A new job action supersedes pending reads and actions, even before the new job is known. */
  readonly runAction = async (
    busy: Ref<boolean>,
    action: () => Promise<Job>,
    onSuccess: () => void,
    downloadOnSuccess = false
  ): Promise<void> => {
    if (this.disposed) return
    this.invalidateRequests()
    const current = this.requests.capture()
    this.pendingAction = busy
    busy.value = true
    this.errorMessage.value = ''
    let next: Job
    try {
      next = await action()
    } catch (error) {
      if (!current()) return
      this.invalidateRequests()
      this.errorMessage.value = formatApiErrorFeedback(error)
      this.polling.schedule(this.active.value)
      return
    }
    if (!current()) return
    this.setJob(next, true, downloadOnSuccess)
    onSuccess()
  }

  readonly cancel = async (): Promise<void> => {
    const currentJob = this.job.value
    if (!currentJob || this.cancelling.value) return
    this.downloadId = undefined
    await this.runAction(
      this.cancelling,
      () => cancelJob(currentJob.id),
      () =>
        window.$message.success(errorText('Cancellation requested.', 'İptal isteği gönderildi.'))
    )
  }

  readonly download = async (): Promise<void> => {
    const currentJob = this.job.value
    if (!currentJob || this.disposed || this.downloading.value) return
    const current = this.downloads.begin()
    this.downloading.value = true
    try {
      await downloadJob(currentJob, current)
    } catch (error) {
      if (current()) this.errorMessage.value = formatApiErrorFeedback(error)
    } finally {
      if (current()) this.downloading.value = false
    }
  }

  readonly openJobCenter = (): void => {
    if (this.job.value) {
      void this.router.push({ name: 'jobs', query: { job: this.job.value.id } })
    }
  }

  /** Detach the old input and invalidate any outstanding restoration/poll. */
  readonly reset = (queryUpdates: LocationQueryRaw = {}): void => {
    this.invalidateRequests()
    this.downloads.invalidate()
    this.downloadId = undefined
    this.navigation = undefined
    this.job.value = null
    this.cancelling.value = false
    this.downloading.value = false
    this.errorMessage.value = ''
    const query = { ...this.route.query, ...queryUpdates }
    delete query[this.queryKey]
    void this.router.replace({ query })
  }

  readonly dispose = (): void => {
    this.disposed = true
    this.invalidateRequests()
    this.downloads.invalidate()
  }

  get bindings() {
    return {
      active: this.active,
      cancel: this.cancel,
      cancelling: this.cancelling,
      download: this.download,
      downloading: this.downloading,
      errorMessage: this.errorMessage,
      job: this.job,
      openJobCenter: this.openJobCenter,
      refresh: () => (this.job.value ? this.refresh(this.job.value.id, true) : this.restore()),
      reset: this.reset,
      runAction: this.runAction,
      setJob: this.setJob
    }
  }

  private invalidateRequests(): void {
    this.read?.abort()
    this.read = undefined
    this.requests.invalidate()
    this.polling.stop()
    if (this.pendingAction) this.pendingAction.value = false
    this.pendingAction = undefined
  }
}

/** Keep one page-owned durable job current and expose its safe actions. */
export function usePageJob(queryKey: string, { downloadOnSuccess = false } = {}) {
  const monitor = new PageJobMonitor(queryKey, useRoute(), useRouter(), downloadOnSuccess)
  onMounted(monitor.restore)
  onBeforeUnmount(monitor.dispose)
  return monitor.bindings
}
