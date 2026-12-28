import type { AxiosResponse } from 'axios'
import { inject, provide, ref, type InjectionKey, type Ref } from 'vue'
import { apiClient } from '@/shared/api/http'
import type {
  Presentation,
  PresentationSlide,
  PresentationSummary
} from '@/features/tools/models/presentation'
import { API_PATHS } from '@/shared/api/apiPaths'
import type { Job } from '@/features/jobs/api/jobs'
import { getPaginatedResults, type PaginatedResponse } from '@/shared/services/pagination'

const presentationPath = `${API_PATHS.presentations}/presentations`

export interface PresentationController {
  loading: Ref<boolean>
  presentations: Ref<PresentationSummary[]>
  page: Ref<number>
  count: Ref<number>
  pageSize: number
  uploadPresentation(form: FormData, idempotencyKey: string): Promise<Job>
  fetchPresentations(page?: number): Promise<PresentationSummary[]>
  removePresentation(id: string): Promise<void>
  reconvertPresentation(id: string, idempotencyKey: string): Promise<Job>
  deleteSlide(id: string): Promise<void>
  loadPresentation(id: string): Promise<Presentation>
  currentConversion(id: string): Promise<string | null>
  presentationForJob(jobId: string): string | undefined
  updateSlide(id: string, form: FormData): Promise<PresentationSlide>
}

const presentationControllerKey: InjectionKey<PresentationController> =
  Symbol('presentation-controller')

/** Create state owned by one presentation route visit. */
export function createPresentationController(): PresentationController {
  const loading = ref(false)
  const presentations = ref<PresentationSummary[]>([])
  const page = ref(1)
  const count = ref(0)
  const pageSize = 25
  let listRequest = 0
  const presentationsByJob = new Map<string, string>()

  async function request<T>(operation: () => Promise<AxiosResponse<T>>): Promise<T> {
    loading.value = true
    try {
      return (await operation()).data
    } finally {
      loading.value = false
    }
  }

  async function uploadPresentation(form: FormData, idempotencyKey: string): Promise<Job> {
    return request(() =>
      apiClient.post<Job>(`${presentationPath}/upload/`, form, {
        headers: { 'Idempotency-Key': idempotencyKey }
      })
    )
  }

  async function fetchPresentations(nextPage = page.value): Promise<PresentationSummary[]> {
    const sequence = ++listRequest
    const payload = await request(() =>
      apiClient.get<PaginatedResponse<PresentationSummary>>(`${presentationPath}/`, {
        params: { page: nextPage, page_size: pageSize }
      })
    )
    if (sequence !== listRequest) return []
    count.value = payload.count
    page.value = nextPage
    presentations.value = getPaginatedResults<PresentationSummary>(payload).map((row) => ({
      ...row,
      id: String(row.id)
    }))
    for (const deck of presentations.value) {
      if (deck.conversion_job_id) presentationsByJob.set(deck.conversion_job_id, deck.id)
    }
    return presentations.value
  }

  async function removePresentation(id: string): Promise<void> {
    await request(() => apiClient.delete<void>(`${presentationPath}/${id}/`))
    const remaining = Math.max(0, count.value - 1)
    await fetchPresentations(Math.max(1, Math.min(page.value, Math.ceil(remaining / pageSize))))
  }

  async function reconvertPresentation(id: string, idempotencyKey: string): Promise<Job> {
    const job = await request(() =>
      apiClient.post<Job>(
        `${presentationPath}/${id}/reconvert/`,
        {},
        { headers: { 'Idempotency-Key': idempotencyKey } }
      )
    )
    presentationsByJob.set(job.id, id)
    const presentation = presentations.value.find((item) => item.id === id)
    if (presentation) {
      presentation.status = 'pending'
      presentation.conversion_job_id = job.id
    }
    return job
  }

  async function deleteSlide(id: string): Promise<void> {
    await request(() => apiClient.delete<void>(`${API_PATHS.presentations}/slides/${id}/`))
  }

  async function loadPresentation(id: string): Promise<Presentation> {
    return normalizePresentation(
      await request(() => apiClient.get<Presentation>(`${presentationPath}/${id}/`))
    )
  }

  /** Resolve a conflict from the owner's latest deck, never from a matching title. */
  async function currentConversion(id: string) {
    const sequence = listRequest
    const current = await loadPresentation(id)
    if (current.id !== id || sequence !== listRequest) return null
    const row = presentations.value.find((item) => item.id === id)
    if (row) {
      row.status = current.status
      row.conversion_job_id = current.conversion_job_id
      row.slide_count = current.slides.length
    }
    if (current.conversion_job_id) presentationsByJob.set(current.conversion_job_id, id)
    return current.conversion_job_id
  }

  async function updateSlide(id: string, form: FormData): Promise<PresentationSlide> {
    return normalizeSlide(
      await request(() =>
        apiClient.patch<PresentationSlide>(`${API_PATHS.presentations}/slides/${id}/`, form)
      )
    )
  }

  return {
    loading,
    presentations,
    page,
    count,
    pageSize,
    uploadPresentation,
    fetchPresentations,
    removePresentation,
    reconvertPresentation,
    deleteSlide,
    loadPresentation,
    currentConversion,
    presentationForJob: (jobId: string) => presentationsByJob.get(jobId),
    updateSlide
  }
}

export function providePresentationController(controller = createPresentationController()) {
  provide(presentationControllerKey, controller)
  return controller
}

export function usePresentationController(): PresentationController {
  const controller = inject(presentationControllerKey)
  if (!controller) throw new Error('Presentation controller is outside its route boundary.')
  return controller
}

function normalizePresentation(presentation: Presentation): Presentation {
  return {
    ...presentation,
    id: String(presentation.id),
    slides: (presentation.slides || []).map(normalizeSlide)
  }
}

function normalizeSlide(slide: PresentationSlide): PresentationSlide {
  return { ...slide, id: String(slide.id) }
}
