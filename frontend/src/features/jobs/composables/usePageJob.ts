import { computed, onBeforeUnmount, onMounted, ref, type Ref } from 'vue'
import {
  useRoute,
  useRouter,
  type LocationQueryRaw,
  type RouteLocationNormalizedLoaded,
  type Router
} from 'vue-router'
import { formatApiError } from '@/shared/api/apiError'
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
  readonly errorMessage = ref('')
  readonly cancelling = ref(false)
  readonly downloading = ref(false)
  readonly active = computed(() => isActiveJobStatus(this.job.value?.status))
  private readonly requests = useLatestRequest()
  private readonly downloads = useLatestRequest()
  private readonly polling = usePolling(() => this.refresh())
  private pendingAction?: Ref<boolean>
  private disposed = false

  constructor(
    private readonly queryKey: string,
    private readonly route: RouteLocationNormalizedLoaded,
    private readonly router: Router
  ) {}

  readonly restore = async (): Promise<void> => {
    const jobId = this.route.query[this.queryKey]
    if (typeof jobId === 'string') await this.refresh(jobId, true)
  }

  readonly refresh = async (jobId = this.job.value?.id, clearError = false): Promise<void> => {
    if (!jobId || this.disposed || this.pendingAction) return
    this.polling.stop()
    const current = this.requests.begin()
    try {
      const next = await fetchJob(jobId)
      if (!current()) return
      this.setJob(next, false)
      // An automatic poll of the previous job cannot resolve a failed submission.
      if (clearError) this.errorMessage.value = ''
    } catch (error) {
      if (!current()) return
      this.errorMessage.value = formatApiError(error)
    }
  }

  readonly setJob = (nextJob: Job, updateUrl = true): void => {
    if (this.disposed) return
    this.invalidateRequests()
    if (updateUrl || this.job.value?.id !== nextJob.id) {
      this.downloads.invalidate()
      this.cancelling.value = false
      this.downloading.value = false
    }
    this.job.value = nextJob
    if (updateUrl) {
      void this.router.replace({
        query: { ...this.route.query, [this.queryKey]: nextJob.id }
      })
    }
    this.polling.schedule(this.active.value)
  }

  /** A new job action supersedes pending reads and actions, even before the new job is known. */
  readonly runAction = async (
    busy: Ref<boolean>,
    action: () => Promise<Job>,
    onSuccess: () => void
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
      this.errorMessage.value = formatApiError(error)
      this.polling.schedule(this.active.value)
      return
    }
    if (!current()) return
    this.setJob(next)
    onSuccess()
  }

  readonly cancel = async (): Promise<void> => {
    const currentJob = this.job.value
    if (!currentJob || this.cancelling.value) return
    await this.runAction(
      this.cancelling,
      () => cancelJob(currentJob.id),
      () => window.$message.success('Cancellation requested.')
    )
  }

  readonly download = async (): Promise<void> => {
    const currentJob = this.job.value
    if (!currentJob || this.disposed || this.downloading.value) return
    const current = this.downloads.begin()
    this.downloading.value = true
    try {
      await downloadJob(currentJob)
    } catch (error) {
      if (current()) this.errorMessage.value = formatApiError(error)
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
    this.requests.invalidate()
    this.polling.stop()
    if (this.pendingAction) this.pendingAction.value = false
    this.pendingAction = undefined
  }
}

/** Keep one page-owned durable job current and expose its safe actions. */
export function usePageJob(queryKey: string) {
  const monitor = new PageJobMonitor(queryKey, useRoute(), useRouter())
  onMounted(monitor.restore)
  onBeforeUnmount(monitor.dispose)
  return monitor.bindings
}
