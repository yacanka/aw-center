import type { ICompDoc } from '@/features/compliance/models/compdocs'

/** Convert a stored workflow status into an operator-facing label. */
export function humanizeCompdocStatus(status: unknown): string {
  const words = String(status || 'unknown')
    .replaceAll('_', ' ')
    .replaceAll('-', ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

/** Distinguish matching names and numbers from different issuers. */
export function withCompany(label: string, company?: string): string {
  return company ? `${label} · ${company}` : label
}

/** Return the most useful stable reference for a compliance document. */
export function getCompdocReference(document: ICompDoc): string {
  return withCompany(
    document.document_no || document.cover_page_no || document.document_name,
    document.company
  )
}

/** Join present values without displaying empty separators. */
export function joinCompdocValues(values: unknown[], fallback = 'Not assigned'): string {
  const presentValues = values
    .filter((value) => value !== null && value !== undefined)
    .map(String)
    .map((value) => value.trim())
    .filter(Boolean)
  return presentValues.join(', ') || fallback
}
