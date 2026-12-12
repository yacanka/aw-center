import { inject, provide, reactive, type InjectionKey } from 'vue'
import { apiClient } from '@/shared/api/http'
import type {
  ICompDoc,
  ICompDocFieldMetadata,
  IHistory
} from '@/features/compliance/models/compdocs'
import { withCompdocDisplayStatus } from '@/features/compliance/api/compdocStatus'
import {
  buildCompdocCreatePayload,
  type CompDocUpdatePayload
} from '@/features/compliance/api/compdocPayload'
import { normalizeCompdoc, normalizeCompdocFields } from '@/features/compliance/api/compdocContract'
import { handleRequest } from '@/shared/composables/promise'
import { compdocCollectionPath, compdocDocumentPath } from '@/shared/api/apiPaths'
import { notifyError, notifySuccess } from '@/shared/services/notify'
import { formatApiError } from '@/shared/api/apiError'
import {
  fetchCompdocOptions,
  isCompdocPanelReference,
  type CompdocAtaOption,
  type CompdocPanelReference
} from '@/features/compliance/api/compdocOptions'
import { toTitleCase } from '@/shared/utils/text'
import {
  compactPaginationQuery,
  getPaginationMeta,
  type PaginationMeta,
  type PaginationQuery
} from '@/shared/services/pagination'

interface CompdocState {
  projectName: string
  compdocs: ICompDoc[]
  selectedDocument: ICompDoc | null
  loading: boolean
  listRequestId: number
  fields: ICompDocFieldMetadata[]
  fieldsSchemaVersion: number
  fieldsError: string | null
  pagination: PaginationMeta
  panels: CompdocPanelReference[]
  atas: CompdocAtaOption[]
  lastQuery: PaginationQuery
}

export interface CompdocController extends CompdocState {
  readonly getCompdocs: ICompDoc[]
  readonly getProjectName: string
  readonly getUploadUrl: string
  readonly isLoading: boolean
  readonly getPanels: CompdocPanelReference[]
  readonly getPanelOptions: Array<{ label: string; value: number }>
  readonly getSignaturePanelOptions: Array<{ label: string; value: string }>
  readonly getAtaOptions: Array<{ label: string; value: string }>
  setProjectName(name: string): void
  clearList(): void
  fetchCompDocFields(): Promise<unknown>
  fetchReferencePanels(): Promise<void>
  fetchCompdocs(query?: PaginationQuery): Promise<void>
  createCompdoc(data: ICompDoc): Promise<void>
  acceptCreatedCompdoc(data: unknown): ICompDoc
  acceptUpdatedCompdoc(data: unknown): ICompDoc
  updateCompdoc(id: string, data: CompDocUpdatePayload): Promise<void>
  fetchCompdoc(id: string): Promise<ICompDoc>
  archiveCompdoc(id: string, version: number, reason: string): Promise<void>
  restoreCompdoc(id: string, version: number, reason: string): Promise<void>
  setArchiveState(id: string, version: number, reason: string, archived: boolean): Promise<void>
  fetchHistory(id: string): Promise<IHistory[]>
}

const compdocControllerKey: InjectionKey<CompdocController> = Symbol('compdoc-controller')

/** Create compliance table state scoped to one route visit. */
export function createCompdocController(): CompdocController {
  const state = reactive<CompdocState>({
    projectName: '',
    compdocs: [],
    selectedDocument: null,
    loading: true,
    listRequestId: 0,
    fields: [],
    fieldsSchemaVersion: 0,
    fieldsError: null,
    pagination: { count: 0, next: null, previous: null },
    panels: [],
    atas: [],
    lastQuery: {}
  })
  const controller = state as CompdocController

  Object.defineProperties(controller, {
    getCompdocs: { get: () => state.compdocs.map((row) => withCompdocDisplayStatus(row)) },
    getProjectName: { get: () => state.projectName },
    getUploadUrl: { get: () => compdocCollectionPath(state.projectName) },
    isLoading: { get: () => state.loading },
    getPanels: { get: () => [...state.panels] },
    getPanelOptions: { get: () => panelOptions(state.panels) },
    getSignaturePanelOptions: { get: () => signaturePanelOptions(state.panels) },
    getAtaOptions: { get: () => state.atas }
  })

  controller.setProjectName = (name) => {
    if (state.projectName === name) return
    state.projectName = name
    state.selectedDocument = null
    state.panels = []
    state.atas = []
    state.lastQuery = {}
  }
  controller.clearList = () => {
    state.listRequestId += 1
    state.compdocs = []
    state.loading = false
  }
  controller.fetchCompDocFields = () => fetchCompDocFields(state)
  controller.fetchReferencePanels = () => fetchReferencePanels(state)
  controller.fetchCompdocs = (query) => fetchCompdocs(state, query)
  controller.createCompdoc = (data) => createCompdoc(state, data)
  controller.acceptCreatedCompdoc = (data) => acceptChangedCompdoc(state, data, true)
  controller.acceptUpdatedCompdoc = (data) => acceptChangedCompdoc(state, data, false)
  controller.updateCompdoc = (id, data) => updateCompdoc(state, id, data)
  controller.fetchCompdoc = (id) => fetchCompdoc(state, id)
  controller.archiveCompdoc = (id, version, reason) =>
    setArchiveState(state, id, version, reason, true)
  controller.restoreCompdoc = (id, version, reason) =>
    setArchiveState(state, id, version, reason, false)
  controller.setArchiveState = (id, version, reason, archived) =>
    setArchiveState(state, id, version, reason, archived)
  controller.fetchHistory = (id) => fetchHistory(state, id)
  return controller
}

export function provideCompdocController(
  controller = createCompdocController()
): CompdocController {
  provide(compdocControllerKey, controller)
  return controller
}

export function useCompdocController(): CompdocController {
  const controller = inject(compdocControllerKey)
  if (!controller) throw new Error('CompDoc controller is outside its route boundary.')
  return controller
}

async function fetchCompDocFields(state: CompdocState): Promise<unknown> {
  const requestedProject = state.projectName
  state.fieldsError = null
  try {
    return await handleRequest<unknown>(
      apiClient.get(`${compdocCollectionPath(state.projectName)}fields/`),
      (data) => {
        if (state.projectName !== requestedProject) return
        const fields = normalizeCompdocFields(data)
        state.fields = fields.fields
        state.fieldsSchemaVersion = fields.schema_version
      },
      (message) => {
        if (state.projectName !== requestedProject) return
        state.fields = []
        state.fieldsError = message
        notifyError(message)
      }
    )
  } catch {
    return null
  }
}

async function fetchCompdocs(state: CompdocState, query?: PaginationQuery): Promise<void> {
  const requestedProject = state.projectName
  if (query) state.lastQuery = { ...query }
  const requestedQuery = query || state.lastQuery
  const params = compactPaginationQuery(requestedQuery)
  // An empty CAT is the dashboard's Unspecified slice.
  if (requestedQuery.dashboard_cat === '') params.dashboard_cat = ''
  const requestId = ++state.listRequestId
  const isCurrent = () =>
    state.projectName === requestedProject && state.listRequestId === requestId
  state.loading = true
  const response = await handleRequest<unknown[]>(
    apiClient.get(compdocCollectionPath(state.projectName), {
      params,
      paramsSerializer: { indexes: null }
    }),
    (data) => {
      if (isCurrent()) state.compdocs = data.map(normalizeCompdoc)
    },
    (message) => {
      if (isCurrent()) notifyError(message)
    },
    () => {
      if (isCurrent()) state.loading = false
    }
  )
  if (isCurrent()) state.pagination = getPaginationMeta<ICompDoc>(response) || state.pagination
}

async function fetchReferencePanels(state: CompdocState): Promise<void> {
  const requestedProject = state.projectName
  try {
    const [options, atas] = await Promise.all([
      fetchCompdocOptions(requestedProject, 'panel'),
      fetchCompdocOptions(requestedProject, 'ata')
    ])
    if (state.projectName !== requestedProject) return
    state.panels = options.filter(isCompdocPanelReference)
    state.atas = atas
  } catch (error) {
    if (state.projectName !== requestedProject) return
    state.panels = []
    state.atas = []
    notifyError(formatApiError(error))
  }
}

function hasDashboardSlice(state: CompdocState) {
  return (
    state.lastQuery.dashboard_delivery !== undefined ||
    state.lastQuery.dashboard_cat !== undefined ||
    state.lastQuery.dashboard_quality !== undefined ||
    state.lastQuery.dashboard_risk !== undefined
  )
}

function refreshDashboardSlice(state: CompdocState) {
  if (!hasDashboardSlice(state)) return false
  const requestId = state.listRequestId
  const project = state.projectName
  // Refresh after the mutation's loading handler, unless a newer list request already started.
  queueMicrotask(() => {
    if (state.projectName === project && state.listRequestId === requestId) {
      void fetchCompdocs(state).catch(() => undefined)
    }
  })
  return true
}

function acceptChangedCompdoc(state: CompdocState, payload: unknown, created: boolean) {
  const document = normalizeCompdoc(payload)
  if (document.project && document.project !== state.projectName) return document
  // A direct link can select a document outside the current filtered page.
  if (
    document.id &&
    state.selectedDocument?.id === document.id &&
    (document.version ?? 0) >= (state.selectedDocument.version ?? 0)
  ) {
    state.selectedDocument = document
  }
  if (
    document.panel_assignments?.some(
      (item) => !state.panels.some((panel) => panel.id === item.panel)
    )
  ) {
    void fetchReferencePanels(state)
  }
  if (refreshDashboardSlice(state)) return document
  if (created) state.compdocs.unshift(document)
  else {
    const index = state.compdocs.findIndex((item) => item.id === document.id)
    if (index >= 0) state.compdocs[index] = document
  }
  return document
}

async function createCompdoc(state: CompdocState, data: ICompDoc): Promise<void> {
  state.loading = true
  await handleRequest<unknown>(
    apiClient.post(compdocCollectionPath(state.projectName), buildCompdocCreatePayload(data)),
    (payload) => {
      acceptChangedCompdoc(state, payload, true)
      notifySuccess('New document added successfully.')
    },
    notifyError,
    () => (state.loading = false)
  )
}

async function updateCompdoc(
  state: CompdocState,
  id: string,
  data: CompDocUpdatePayload
): Promise<void> {
  state.loading = true
  await handleRequest<unknown>(
    apiClient.put(`${compdocDocumentPath(state.projectName, id)}/`, data),
    (payload) => {
      acceptChangedCompdoc(state, payload, false)
      notifySuccess('Updated successfully.')
    },
    notifyError,
    () => (state.loading = false)
  )
}

async function fetchCompdoc(state: CompdocState, id: string): Promise<ICompDoc> {
  const response = await apiClient.get<unknown>(`${compdocDocumentPath(state.projectName, id)}/`)
  const document = normalizeCompdoc(response.data)
  if (hasDashboardSlice(state)) return document
  const index = state.compdocs.findIndex((item) => item.id === id)
  if (index >= 0) state.compdocs[index] = document
  return document
}

async function setArchiveState(
  state: CompdocState,
  id: string,
  version: number,
  reason: string,
  archived: boolean
): Promise<void> {
  state.loading = true
  await handleRequest<{ id: string; version: number }>(
    apiClient.post(
      `${compdocDocumentPath(state.projectName, id)}/${archived ? 'archive' : 'restore'}/`,
      { version, reason }
    ),
    () => {
      state.compdocs = state.compdocs.filter((document) => document.id !== id)
      refreshDashboardSlice(state)
      notifySuccess(archived ? 'Document archived successfully.' : 'Document restored.')
    },
    notifyError,
    () => (state.loading = false)
  )
}

async function fetchHistory(state: CompdocState, id: string): Promise<IHistory[]> {
  state.loading = true
  let history: IHistory[] = []
  await handleRequest<IHistory[]>(
    apiClient.get(`${compdocDocumentPath(state.projectName, id)}/history/`),
    (data) => (history = data),
    notifyError,
    () => (state.loading = false)
  )
  return history
}

function panelOptions(panels: CompdocPanelReference[]) {
  return [...panels]
    .sort((left, right) => left.name.localeCompare(right.name, 'tr', { sensitivity: 'base' }))
    .map((panel) => ({
      label: toTitleCase(panel.name),
      value: panel.id
    }))
}

function signaturePanelOptions(panels: CompdocPanelReference[]) {
  return [...new Set(panels.map((panel) => panel.name))]
    .sort((left, right) => left.localeCompare(right, 'tr', { sensitivity: 'base' }))
    .map((name) => ({ label: toTitleCase(name), value: name }))
}
