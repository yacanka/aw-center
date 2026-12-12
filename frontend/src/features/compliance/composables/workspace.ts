import { computed, h, ref, toRef } from 'vue'
import { formatApiError } from '@/shared/api/apiError'
import { NInput } from 'naive-ui'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import {
  currentCompdoc,
  type CompdocController
} from '@/features/compliance/composables/compdocController'
import { withCompdocDisplayStatus } from '@/features/compliance/api/compdocStatus'

/** Coordinate the selected row and its document workspace. */
export function useCompdocWorkspace(store: CompdocController) {
  const selectedDocument = toRef(store, 'selectedDocument')
  const workspaceVisible = ref(false)
  let selectionId = 0
  let workspaceRefreshRequest = 0
  const activeDocument = computed(() => {
    const document = selectedDocument.value && currentCompdoc(store, selectedDocument.value)
    return document ? withCompdocDisplayStatus(document) : null
  })

  function openWorkspace(document: ICompDoc) {
    const latest = currentCompdoc(store, document)
    if (!latest) return
    selectionId += 1
    selectedDocument.value = latest
    workspaceVisible.value = true
  }

  function closeWorkspace() {
    selectionId += 1
    workspaceVisible.value = false
    selectedDocument.value = null
  }

  async function refreshWorkspaceDocument() {
    const requestId = ++workspaceRefreshRequest
    const documentId = activeDocument.value?.id
    const scope = store.scope
    const selection = selectionId
    const isCurrent = () =>
      requestId === workspaceRefreshRequest &&
      scope === store.scope &&
      selection === selectionId &&
      workspaceVisible.value &&
      activeDocument.value?.id === documentId
    await store.fetchCompdocs()
    if (!documentId || !isCurrent()) return
    try {
      // The controller updates the selection in place. Reopening would invalidate its dialog.
      await store.fetchCompdoc(documentId)
    } catch (error) {
      if (isCurrent()) window.$message.error(formatApiError(error))
    }
  }

  function rowProps(document: ICompDoc) {
    return {
      class: selectedDocument.value?.id === document.id ? 'compdoc-row--selected' : '',
      tabindex: 0,
      title: `Double-click to open ${document.document_name}`,
      'aria-label': `Double-click or press Enter to open document workspace for ${document.document_name}`,
      onDblclick: () => openWorkspace(document),
      onKeydown: (event: KeyboardEvent) => {
        if (event.target === event.currentTarget && (event.key === 'Enter' || event.key === ' ')) {
          event.preventDefault()
          openWorkspace(document)
        }
      }
    }
  }

  function confirmDocumentDeletion(document: ICompDoc) {
    const scope = store.scope
    const selection = selectionId
    const isCurrent = () =>
      store.scope === scope &&
      selectionId === selection &&
      selectedDocument.value?.id === document.id
    const reason = ref('')
    const restoring = Boolean(document.is_archived)
    window.$dialog.error({
      title: restoring ? 'Restore compliance document' : 'Archive compliance document',
      content: () =>
        h(NInput, {
          value: reason.value,
          placeholder: `Reason for ${restoring ? 'restoring' : 'archiving'} “${document.document_name}” (optional)`,
          maxlength: 255,
          'onUpdate:value': (value: string) => (reason.value = value)
        }),
      positiveText: restoring ? 'Restore document' : 'Archive document',
      negativeText: 'Cancel',
      onPositiveClick: async () => {
        if (!isCurrent() || !document.id || !document.version) return
        try {
          if (document.is_archived) {
            await store.restoreCompdoc(document.id, document.version, reason.value)
          } else {
            await store.archiveCompdoc(document.id, document.version, reason.value)
          }
          if (isCurrent()) closeWorkspace()
        } catch {
          // The shared request handler presents the recoverable API error.
        }
      }
    })
  }

  return {
    get selectionVersion() {
      return selectionId
    },
    activeDocument,
    closeWorkspace,
    confirmDocumentDeletion,
    openWorkspace,
    refreshWorkspaceDocument,
    rowProps,
    selectedDocument,
    workspaceVisible
  }
}
