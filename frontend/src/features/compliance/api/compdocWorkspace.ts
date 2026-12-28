import type { ICompDoc } from '@/features/compliance/models/compdocs'

/** Normalize standard stage names while preserving project-specific labels. */
export function humanizeCompdocStatus(status: unknown, label?: string): string {
  if (status === 'expected' && (!label || ['expected', 'in design'].includes(label.toLowerCase())))
    return 'In design'
  if (label) return label
  if (status === 'to_be_issued') return 'In Design'
  if (status === 'missing_target') return 'In Design (date missing)'
  const words = String(status || 'unknown')
    .replaceAll('_', ' ')
    .replaceAll('-', ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

/** Keep the route's publication codes separate from the labels shown above both registers. */
export function deliveryFilterLabel(delivery: string, label?: string) {
  switch (delivery) {
    case 'all':
      return 'Total documents'
    case 'approved':
      return 'Authority approved'
    case 'issued':
      return 'Actual'
    case 'remaining':
      return 'Not issued'
    default: {
      const actual = delivery.startsWith('issued:')
      const status = delivery.replace(/^issued:/, '')
      return `${actual ? 'Actual' : 'Not issued'} · ${humanizeCompdocStatus(status, label)}`
    }
  }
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
