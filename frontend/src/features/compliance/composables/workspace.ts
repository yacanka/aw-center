import { showErrorMessage } from '@/shared/services/notify'
import { computed, ref, toRef } from 'vue'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import {
  currentCompdoc,
  type CompdocController
} from '@/features/compliance/composables/compdocController'
import { withCompdocDisplayStatus } from '@/features/compliance/api/compdocStatus'
import { withCompany } from '../api/compdocWorkspace'

/** Coordinate the selected row and its document workspace. */
export function useCompdocWorkspace(store: CompdocController, onDeleted?: (id: string) => void) {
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
      if (isCurrent()) showErrorMessage(formatApiErrorFeedback(error))
    }
  }

  function rowProps(document: ICompDoc) {
    const label = withCompany(document.document_name, document.company)
    return {
      class: selectedDocument.value?.id === document.id ? 'compdoc-row--selected' : '',
      tabindex: 0,
      title: `Double-click to open ${label}`,
      'aria-label': `Double-click or press Enter to open document workspace for ${label}`,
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
    const { id, version, document_name, document_no } = document
    if (!id || !version || !isCurrent()) return
    const label = withCompany(
      document_no ? `${document_name} (${document_no})` : document_name,
      document.company
    )
    const dialog = window.$dialog.error({
      title: 'Delete document?',
      content: `“${label}” will be permanently deleted. This action cannot be undone.`,
      positiveText: 'Delete',
      negativeText: 'Cancel',
      maskClosable: false,
      onPositiveClick: async () => {
        if (!isCurrent()) return
        if (dialog.loading) return false
        dialog.loading = true
        dialog.closable = false
        dialog.closeOnEsc = false
        dialog.negativeButtonProps = { disabled: true }
        try {
          await store.deleteCompdoc(id, version)
        } catch {
          // The shared request handler presents the error. Keep the workspace open.
          return
        }
        if (scope !== store.scope) return
        if (selectedDocument.value?.id === id) closeWorkspace()
        onDeleted?.(id)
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
