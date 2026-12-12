import type { AxiosError, AxiosResponse } from 'axios'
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
  readonly loading: boolean
  listPending: boolean
  readonly scopeVersion: number
  scope: { version: number; pending: number; revisions: Map<string, ICompDoc> }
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
    get loading() {
      return this.listPending || this.scope.pending > 0
    },
    listPending: false,
    get scopeVersion() {
      return this.scope.version
    },
    scope: { version: 0, pending: 0, revisions: new Map() },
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
    controller.clearList()
    state.projectName = name
  }
  controller.clearList = () => {
    // Revisiting the same project must not revive earlier requests.
    state.scope = { version: state.scopeVersion + 1, pending: 0, revisions: new Map() }
    state.listRequestId += 1
    state.listPending = false
    state.compdocs = []
    state.selectedDocument = null
    state.fields = []
    state.fieldsSchemaVersion = 0
    state.fieldsError = null
    state.pagination = { count: 0, next: null, previous: null }
    state.panels = []
    state.atas = []
    state.lastQuery = {}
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
  const scope = state.scopeVersion
  state.fieldsError = null
  try {
    return await handleRequest<unknown>(
      apiClient.get(`${compdocCollectionPath(state.projectName)}fields/`),
      (data) => {
        if (state.scopeVersion !== scope) return
        const fields = normalizeCompdocFields(data)
        state.fields = fields.fields
        state.fieldsSchemaVersion = fields.schema_version
      },
      (message) => {
        if (state.scopeVersion !== scope) return
        state.fields = []
        state.fieldsError = message
        notifyError(message)
      }
    )
  } catch {
    return null
  }
}

// DRF uses NOT_FOUND for both invalid pages and missing resources.
function isInvalidPage(error: AxiosError<{ code?: string; detail?: string }>) {
  const response = error?.response
  return (
    response?.status === 404 &&
    response.data?.code === 'NOT_FOUND' &&
    response.data.detail === 'Invalid page.'
  )
}

async function fetchCompdocs(
  state: CompdocState,
  query?: PaginationQuery,
  afterWrite = false
): Promise<void> {
  const requestedProject = state.projectName
  if (query) state.lastQuery = { ...query }
  const requestedQuery = query || state.lastQuery
  const params = compactPaginationQuery(requestedQuery)
  // An empty CAT is the dashboard's Unspecified slice.
  if (requestedQuery.dashboard_cat === '') params.dashboard_cat = ''
  const requestId = ++state.listRequestId
  const isCurrent = () =>
    state.projectName === requestedProject && state.listRequestId === requestId
  state.listPending = true
  const getPage = (params: PaginationQuery) =>
    apiClient.get<unknown[]>(compdocCollectionPath(requestedProject), {
      params,
      paramsSerializer: { indexes: null }
    })
  let request = getPage(params)
  if (afterWrite && (params.page ?? 1) > 1) {
    // A write can remove the only row on the last page. Keep one request owner across the retry.
    request = request.catch((error) => {
      if (!isCurrent() || !isInvalidPage(error)) throw error
      state.lastQuery = { ...requestedQuery, page: 1 }
      return getPage({ ...params, page: 1 })
    })
  }
  const response = await handleRequest<unknown[]>(
    request,
    (data) => {
      if (!isCurrent()) return
      const previous = new Map(state.compdocs.map((row) => [row.id, row]))
      state.compdocs = data.map(normalizeCompdoc).flatMap((row) => {
        const latest = currentCompdoc(state, row, previous.get(row.id) ?? null)
        if (!latest) return []
        if (latest.id && state.scope.revisions.has(latest.id))
          state.scope.revisions.set(latest.id, latest)
        if (state.selectedDocument?.id === latest.id) state.selectedDocument = latest
        return [latest]
      })
    },
    (message) => {
      if (isCurrent()) notifyError(message)
    },
    () => {
      if (isCurrent()) state.listPending = false
    }
  )
  if (isCurrent()) state.pagination = getPaginationMeta<ICompDoc>(response) || state.pagination
}

async function fetchReferencePanels(state: CompdocState): Promise<void> {
  const scope = state.scopeVersion
  const requestedProject = state.projectName
  try {
    const [options, atas] = await Promise.all([
      fetchCompdocOptions(requestedProject, 'panel'),
      fetchCompdocOptions(requestedProject, 'ata')
    ])
    if (state.projectName !== requestedProject) return
    if (state.scopeVersion !== scope) return
    state.panels = options.filter(isCompdocPanelReference)
    state.atas = atas
  } catch (error) {
    if (state.scopeVersion !== scope) return
    state.panels = []
    state.atas = []
    notifyError(formatApiError(error))
  }
}

// Membership and ordering of filtered pages belong to the server.
function hasRemoteQuery(state: CompdocState) {
  return (
    Object.keys(compactPaginationQuery(state.lastQuery)).some(
      (key) => key !== 'page' && key !== 'page_size'
    ) ||
    state.lastQuery.dashboard_cat === '' ||
    (state.lastQuery.page ?? 1) > 1
  )
}

function refreshAfterWrite(state: CompdocState) {
  if (!state.listPending && !hasRemoteQuery(state)) return
  // Fence the old response immediately, coalesce bulk writes, and yield to any new query.
  const requestId = ++state.listRequestId
  state.listPending = true
  queueMicrotask(() => {
    if (state.listRequestId === requestId)
      void fetchCompdocs(state, state.lastQuery, true).catch(() => undefined)
  })
}

/** Compare only revisions of the same document within the current project. */
export function currentCompdoc(
  state: CompdocState,
  document: ICompDoc,
  row: ICompDoc | null | undefined = state.compdocs.find((item) => item.id === document.id)
): ICompDoc | null {
  if (!document.id || (document.project && document.project !== state.projectName)) return null
  let latest = document
  for (const known of [row, state.selectedDocument, state.scope.revisions.get(document.id)]) {
    if (known?.id === document.id && (known.version ?? 0) > (latest.version ?? 0)) latest = known
  }
  return latest
}

function applyDocument(state: CompdocState, document: ICompDoc, created = false) {
  const latest = currentCompdoc(state, document)
  if (!latest?.id) return null
  // A linked document or a write during initial loading may have no visible row yet.
  state.scope.revisions.set(latest.id, latest)
  if (state.selectedDocument?.id === latest.id) state.selectedDocument = latest
  if (!hasRemoteQuery(state)) {
    const index = state.compdocs.findIndex((row) => row.id === latest.id)
    if (index >= 0) state.compdocs[index] = latest
    else if (created) state.compdocs.unshift(latest)
  }
  return latest
}

function acceptChangedCompdoc(
  state: CompdocState,
  payload: unknown,
  created: boolean,
  id?: string
) {
  const document = normalizeCompdoc(payload)
  if (id && document.id !== id) throw new Error('Unexpected document response.')
  const latest = applyDocument(state, document, created)
  if (!latest) return document
  if (
    latest.panel_assignments?.some((item) => !state.panels.some((panel) => panel.id === item.panel))
  ) {
    void fetchReferencePanels(state)
  }
  refreshAfterWrite(state)
  return latest
}

async function handleDocumentRequest<T>(
  state: CompdocState,
  request: Promise<AxiosResponse<T>>,
  accept: (data: T) => void
): Promise<void> {
  const scope = state.scope
  scope.pending += 1
  await handleRequest<T>(
    request,
    (data) => {
      if (scope === state.scope) accept(data)
    },
    (message) => {
      if (scope === state.scope) notifyError(message)
    },
    () => scope.pending--
  )
}

function createCompdoc(state: CompdocState, data: ICompDoc): Promise<void> {
  return handleDocumentRequest(
    state,
    apiClient.post<unknown>(
      compdocCollectionPath(state.projectName),
      buildCompdocCreatePayload(data)
    ),
    (payload) => {
      acceptChangedCompdoc(state, payload, true)
      notifySuccess('New document added successfully.')
    }
  )
}

function updateCompdoc(state: CompdocState, id: string, data: CompDocUpdatePayload): Promise<void> {
  return handleDocumentRequest(
    state,
    apiClient.put<unknown>(`${compdocDocumentPath(state.projectName, id)}/`, data),
    (payload) => {
      acceptChangedCompdoc(state, payload, false, id)
      notifySuccess('Updated successfully.')
    }
  )
}

async function fetchCompdoc(state: CompdocState, id: string): Promise<ICompDoc> {
  const scope = state.scope
  const response = await apiClient.get<unknown>(`${compdocDocumentPath(state.projectName, id)}/`)
  const document = normalizeCompdoc(response.data)
  if (scope !== state.scope || document.id !== id) throw new Error('Unexpected document response.')
  const latest = applyDocument(state, document)
  if (!latest) throw new Error('Unexpected document project.')
  return latest
}

function setArchiveState(
  state: CompdocState,
  id: string,
  version: number,
  reason: string,
  archived: boolean
): Promise<void> {
  return handleDocumentRequest(
    state,
    apiClient.post<{ id: string; version: number }>(
      `${compdocDocumentPath(state.projectName, id)}/${archived ? 'archive' : 'restore'}/`,
      { version, reason }
    ),
    (result) => {
      if (result.id !== id) return
      const row =
        state.compdocs.find((document) => document.id === id) ??
        state.scope.revisions.get(id) ??
        (state.selectedDocument?.id === id ? state.selectedDocument : null)
      const latest = row && currentCompdoc(state, row)
      if (latest)
        applyDocument(state, { ...latest, version: result.version, is_archived: archived })
      state.compdocs = state.compdocs.filter(
        (document) => document.id !== id || (document.version ?? 0) > result.version
      )
      refreshAfterWrite(state)
      notifySuccess(archived ? 'Document archived successfully.' : 'Document restored.')
    }
  )
}

async function fetchHistory(state: CompdocState, id: string): Promise<IHistory[]> {
  let history: IHistory[] = []
  await handleDocumentRequest(
    state,
    apiClient.get<IHistory[]>(`${compdocDocumentPath(state.projectName, id)}/history/`),
    (data) => (history = data)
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
