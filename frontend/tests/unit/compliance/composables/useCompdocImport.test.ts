// @vitest-environment jsdom
import { effectScope, ref } from 'vue'
import type { UploadCustomRequestOptions } from 'naive-ui'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ImportPreview } from '@/features/compliance/api/compdocImports'

const mocks = vi.hoisted(() => ({
  preview: vi.fn(),
  confirm: vi.fn(),
  fetch: vi.fn(),
  panels: vi.fn()
}))
vi.mock('@/features/compliance/api/compdocImports', () => ({
  previewCompdocImport: mocks.preview,
  confirmCompdocImport: mocks.confirm
}))
vi.mock('@/features/compliance/composables/compdocController', () => ({
  useCompdocController: () => ({
    fetchCompdocs: mocks.fetch,
    fetchCompDocFields: vi.fn().mockResolvedValue(undefined),
    fetchReferencePanels: mocks.panels
  })
}))
import { useCompdocImport } from '@/features/compliance/composables/useCompdocImport'
import { PendingImportReceipt } from '@/features/compliance/api/importReceipt'

const path = 'projects/ozgur/compliance-documents/'
const file = new File(['workbook'], 'documents.xlsx')
const result: ImportPreview = {
  total_rows: 1,
  header_row: 1,
  source_columns: ['Custom title'],
  target_fields: [{ key: 'document_name', label: 'Document Name', required: true }],
  mapped_columns: [{ source: 'Custom title', target: 'document_name' }],
  unmapped_columns: [],
  missing_columns: [],
  invalid_documents: [],
  created_count: 1,
  updated_count: 0,
  unchanged_count: 0,
  rejected_count: 0,
  panel_changes: [],
  confirmation_token: 'reviewed',
  database_state_protected: true
}
let scope: ReturnType<typeof effectScope>
function setup(collection = ref(path)) {
  scope = effectScope()
  return scope.run(() => useCompdocImport(() => collection.value))!
}
function upload() {
  return {
    file: { file },
    onFinish: vi.fn(),
    onError: vi.fn()
  } as unknown as UploadCustomRequestOptions
}

beforeEach(() => {
  vi.clearAllMocks()
  Object.assign(window, {
    $loadingBar: { start: vi.fn(), finish: vi.fn(), error: vi.fn() },
    $notification: { success: vi.fn(), error: vi.fn() }
  })
  mocks.preview.mockResolvedValue(result)
  mocks.confirm.mockResolvedValue({ detail: 'Imported', invalid_documents: [] })
})
afterEach(() => scope.stop())

describe('Excel linking preview workflow', () => {
  it('checks the recorded audit after losing the confirmation response without repeating the write', async () => {
    const flow = setup()
    const receipt = new PendingImportReceipt('progress/receipt/')
    const check = vi
      .spyOn(receipt, 'check')
      .mockRejectedValueOnce(receipt)
      .mockResolvedValueOnce({
        ...result,
        audit_id: 'receipt',
        detail: 'Imported',
        code: 'COMPLIANCE_IMPORT_RECEIPT',
        status: 'success'
      })
    mocks.confirm.mockRejectedValueOnce(receipt)
    await flow.handleUploadReq(upload())
    await flow.confirmImport()
    expect(flow.pendingReceipt.value).toBe(receipt)
    expect(flow.previewNotice.value).toContain('Check its status')
    await flow.confirmImport()
    expect(check).toHaveBeenCalledTimes(2)
    expect(mocks.confirm).toHaveBeenCalledOnce()
    expect(flow.showPreviewModal.value).toBe(false)
    expect(flow.pendingReceipt.value).toBeUndefined()
  })

  it('binds confirmation to the corrected workbook and discards its previous mapping', async () => {
    const flow = setup()
    await flow.handleUploadReq(upload())
    flow.mode.value = 'manual'
    flow.mapping.value = { Title: 'document_name' }
    const corrected = new File(['revised'], 'revised.xlsx')
    mocks.preview.mockResolvedValueOnce({ ...result, confirmation_token: 'revised' })
    await flow.replaceWorkbook(corrected)
    expect(flow.mode.value).toBe('automatic')
    expect(mocks.confirm).not.toHaveBeenCalled()
    await flow.confirmImport()
    expect(mocks.confirm.mock.calls[0].slice(0, 4)).toEqual([path, corrected, 'revised', undefined])
  })
  it('discards stale progress and previews even if the project changes back', async () => {
    const collection = ref(path)
    const flow = setup(collection)
    const callbacks = upload()
    const pending = flow.handleUploadReq(callbacks)
    const [, , , report, signal] = mocks.preview.mock.lastCall!
    collection.value = 'projects/hys/compliance-documents/'
    collection.value = path
    report({ phase: 'reading', percentage: 12 })
    await pending
    expect(flow.showPreviewModal.value).toBe(false)
    expect(flow.progress.value).toBeNull()
    expect(flow.busy.value).toBe(false)
    expect(signal.aborted).toBe(true)
    expect(window.$loadingBar.finish).toHaveBeenCalledOnce()
    expect(callbacks.onError).not.toHaveBeenCalled()
    await flow.validateImport()
    expect(mocks.preview).toHaveBeenCalledOnce()
  })

  it.each(['success', 'conflict'])(
    'ignores a %s response after the dialog scope ends',
    async (outcome) => {
      const flow = setup()
      const callbacks = upload()
      await flow.handleUploadReq(callbacks)
      if (outcome === 'conflict')
        mocks.confirm.mockRejectedValueOnce({ detail: 'Changed', code: 'VERSION_CONFLICT' })
      const pending = flow.confirmImport()
      scope.stop()
      await pending
      expect(callbacks.onFinish).not.toHaveBeenCalled()
      expect(callbacks.onError).not.toHaveBeenCalled()
      expect(window.$notification.success).not.toHaveBeenCalled()
      expect(window.$notification.error).not.toHaveBeenCalled()
      expect(mocks.preview).toHaveBeenCalledOnce()
      expect(mocks.fetch).not.toHaveBeenCalled()
      expect(flow.canConfirm.value).toBe(false)
      expect(window.$loadingBar.finish).toHaveBeenCalledTimes(2)
    }
  )

  it.each(['VERSION_CONFLICT', 'COMPDOC_IMPORT_PREVIEW_EXPIRED'])(
    'refreshes only the preview after %s and waits for another confirmation',
    async (code) => {
      const flow = setup()
      await flow.handleUploadReq(upload())
      mocks.confirm.mockRejectedValueOnce({ code, detail: 'Preview outdated' })
      mocks.preview.mockResolvedValueOnce({ ...result, confirmation_token: 'new-preview' })
      await flow.confirmImport()
      expect(mocks.preview).toHaveBeenCalledTimes(2)
      expect(mocks.confirm).toHaveBeenCalledOnce()
      expect(flow.previewNotice.value).toContain('review it again')
      expect(flow.canConfirm.value).toBe(true)
      await flow.confirmImport()
      expect(mocks.confirm.mock.lastCall?.[2]).toBe('new-preview')
    }
  )

  it('does not automatically revalidate an invalid or mismatched preview', async () => {
    const flow = setup()
    await flow.handleUploadReq(upload())
    mocks.confirm.mockRejectedValueOnce({
      code: 'COMPDOC_IMPORT_PREVIEW_MISMATCH',
      detail: 'Mismatch'
    })
    await flow.confirmImport()
    expect(mocks.preview).toHaveBeenCalledOnce()
    expect(mocks.confirm).toHaveBeenCalledOnce()
    expect(window.$notification.error).toHaveBeenCalledOnce()
  })

  it('keeps a confirmed import successful if the register takes too long to refresh', async () => {
    mocks.fetch.mockRejectedValueOnce(new Error('Register refresh timed out'))
    const flow = setup()
    const callbacks = upload()
    await flow.handleUploadReq(callbacks)
    await flow.confirmImport()
    expect(callbacks.onFinish).toHaveBeenCalledOnce()
    expect(callbacks.onError).not.toHaveBeenCalled()
    expect(flow.showPreviewModal.value).toBe(false)
  })

  it('confirms a name-only import with accepted row warnings and retains the warning details', async () => {
    const warnings = [{ row: 2, code: 'IMPORT_ATA_UNASSIGNED', fields: { ata: ['27-00'] } }]
    mocks.preview.mockResolvedValue({ ...result, warnings, warning_count: 1 })
    mocks.confirm.mockResolvedValue({
      detail: 'Imported',
      warnings,
      warning_count: 1,
      invalid_documents: []
    })
    const flow = setup()
    await flow.handleUploadReq(upload())
    expect(flow.canConfirm.value).toBe(true)
    await flow.confirmImport()
    expect(mocks.confirm).toHaveBeenCalledWith(
      path,
      file,
      'reviewed',
      undefined,
      expect.any(Function),
      expect.any(AbortSignal)
    )
    expect(window.$notification.success).toHaveBeenCalledWith(
      expect.objectContaining({ content: expect.any(Function) })
    )
  })
  it('starts automatically, requires validation after edits, then confirms exact links', async () => {
    const flow = setup()
    await flow.handleUploadReq(upload())
    expect(mocks.preview).toHaveBeenLastCalledWith(
      path,
      file,
      undefined,
      expect.any(Function),
      expect.any(AbortSignal)
    )
    expect(flow.showPreviewModal.value).toBe(true)
    expect(flow.canConfirm.value).toBe(true)
    flow.mode.value = 'manual'
    expect(flow.canConfirm.value).toBe(false)
    await flow.confirmImport()
    expect(mocks.confirm).not.toHaveBeenCalled()
    await flow.validateImport()
    expect(mocks.preview).toHaveBeenLastCalledWith(
      path,
      file,
      { 'Custom title': 'document_name' },
      expect.any(Function),
      expect.any(AbortSignal)
    )
    expect(flow.canConfirm.value).toBe(true)
    flow.mapping.value = { 'Custom title': 'notes' }
    expect(flow.preview.value).toBeNull()
    expect(flow.canConfirm.value).toBe(false)
    flow.mapping.value = { 'Custom title': 'document_name' }
    await flow.validateImport()
    await flow.confirmImport()
    expect(mocks.confirm).toHaveBeenLastCalledWith(
      path,
      file,
      'reviewed',
      { 'Custom title': 'document_name' },
      expect.any(Function),
      expect.any(AbortSignal)
    )
    expect(mocks.fetch).toHaveBeenCalledOnce()
    expect(mocks.panels).toHaveBeenCalledOnce()
    expect(flow.showPreviewModal.value).toBe(false)
  })

  it('opens failed automatic matching for manual recovery and clears preview on validation failure', async () => {
    mocks.preview.mockResolvedValueOnce({
      ...result,
      mapped_columns: [],
      missing_columns: ['document_name'],
      confirmation_token: ''
    })
    const flow = setup()
    await flow.handleUploadReq(upload())
    expect(flow.showPreviewModal.value).toBe(true)
    expect(flow.canConfirm.value).toBe(false)
    flow.mode.value = 'manual'
    flow.mapping.value = { 'Custom title': 'document_name' }
    await flow.validateImport()
    expect(flow.canConfirm.value).toBe(true)
    mocks.preview.mockRejectedValueOnce(new Error('Validation failed'))
    await flow.validateImport()
    expect(flow.preview.value).toBeNull()
    expect(flow.canConfirm.value).toBe(false)
    expect(flow.mapping.value).toEqual({ 'Custom title': 'document_name' })
  })

  it('does not restore stale validation and revalidates when returning to automatic mode', async () => {
    const flow = setup()
    await flow.handleUploadReq(upload())
    flow.mode.value = 'manual'
    let resolve!: (value: ImportPreview) => void
    mocks.preview.mockReturnValueOnce(
      new Promise<ImportPreview>((done) => {
        resolve = done
      })
    )
    const pending = flow.validateImport()
    flow.mapping.value = {}
    resolve(result)
    await pending
    expect(flow.canConfirm.value).toBe(false)
    flow.mode.value = 'automatic'
    await flow.validateImport()
    expect(mocks.preview).toHaveBeenLastCalledWith(
      path,
      file,
      undefined,
      expect.any(Function),
      expect.any(AbortSignal)
    )
    expect(flow.canConfirm.value).toBe(true)
  })
})
