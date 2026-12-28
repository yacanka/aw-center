import type { ICompDoc, PanelAssignment } from '@/features/compliance/models/compdocs'

export interface CompDocWritePayload {
  version?: number
  panel?: number | null
  panel_name?: string
  ata?: string | null
  panel_assignments?: PanelAssignment[]
  unassigned_ata_chapters?: string[]
  cover_page: { number: string; issue?: string; version?: number }
  document_name: string
  company: string
  signature_panel: string[]
  document_no: string
  document_issue: string
  responsible: string
  cat: string | null
  moc: string | null
  moc_values?: string[]
  mom_no: string
  requirements: string[]
  target_date: string | null
  revised_target_date: string | null
  release_date: string | null
  notes: string
  change_reason?: string
}

export type CompDocCreatePayload = Omit<CompDocWritePayload, 'version' | 'change_reason'>
export type CompDocUpdatePayload = CompDocWritePayload

/** Build the explicit create contract and omit every server-owned projection. */
export function buildCompdocCreatePayload(document: ICompDoc): CompDocCreatePayload {
  const {
    version: _version,
    change_reason: _changeReason,
    ...payload
  } = buildWritePayload(document)
  return payload
}

/** Build a versioned update without leaking list, audit, or workflow projections. */
export function buildCompdocUpdatePayload(
  document: ICompDoc,
  original?: ICompDoc
): CompDocUpdatePayload {
  const payload = buildWritePayload(document)
  if (original && original.cover_page_no.trim() !== document.cover_page_no.trim()) {
    delete payload.cover_page.version
    // Linking a different cover must not copy the previous cover's revision.
    if (document.cover_page_no.trim() && original.cover_page_issue === document.cover_page_issue)
      delete payload.cover_page.issue
  }
  return payload
}

function buildWritePayload(document: ICompDoc): CompDocWritePayload {
  return compact({
    version: document.version,
    ...(document.panel_assignments !== undefined
      ? { panel_assignments: document.panel_assignments }
      : {
          panel: document.panel,
          panel_name:
            document.panel === null && document.panel_name ? document.panel_name : undefined,
          ata: document.ata
        }),
    unassigned_ata_chapters: document.unassigned_ata_chapters,
    cover_page: compact({
      number: document.cover_page_no,
      issue: document.cover_page_issue,
      version: document.cover_page_version
    }) as CompDocWritePayload['cover_page'],
    document_name: document.document_name,
    company: document.company,
    signature_panel: document.signature_panel,
    document_no: document.document_no,
    document_issue: document.document_issue,
    responsible: document.responsible,
    cat: document.cat,
    moc: document.moc,
    moc_values:
      document.moc_values?.length || document.moc === 'M' ? document.moc_values : undefined,
    mom_no: document.mom_no,
    requirements: document.requirements,
    target_date: document.target_date || null,
    revised_target_date: document.revised_target_date || null,
    release_date: document.release_date || null,
    notes: document.notes,
    change_reason: document.change_reason
  }) as CompDocWritePayload
}

function compact<T extends Record<string, unknown>>(value: T): Partial<T> {
  return Object.fromEntries(
    Object.entries(value).filter(([, item]) => item !== undefined)
  ) as Partial<T>
}
