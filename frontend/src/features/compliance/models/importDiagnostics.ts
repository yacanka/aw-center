import type { ImportDiagnostic } from '../api/compdocImports'
import { formatTurkishDate } from '@/shared/utils/time'

const calendarFields = new Set([
  'target_date',
  'revised_target_date',
  'release_date',
  'effective_date'
])

const fieldLabels: Record<string, string> = {
  ata: 'ATA',
  document_id: 'Document ID',
  document_no: 'Document number',
  cover_page_no: 'Cover page number',
  pending_reviews: 'Pending reviews'
}

function fieldLabel(field: string): string {
  return fieldLabels[field] ?? (field.charAt(0).toUpperCase() + field.slice(1)).replaceAll('_', ' ')
}

function fieldValue(field: string, value: unknown): string {
  if (Array.isArray(value)) return value.map((item) => fieldValue(field, item)).join(', ')
  if (value && typeof value === 'object') {
    return Object.entries(value)
      .map(([key, item]) => `${fieldLabel(key)}: ${fieldValue(key, item)}`)
      .join(' · ')
  }
  if (calendarFields.has(field) && typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const formatted = formatTurkishDate(value)
    return formatted === '-' ? value : formatted
  }
  return value == null || value === '' ? '—' : String(value)
}

export function diagnosticDocument(issue: ImportDiagnostic): string {
  return [issue.document_no, issue.document_name || issue.name].filter(Boolean).join(' · ')
}

export function diagnosticDetails(issue: ImportDiagnostic): string[] {
  return [
    ...(issue.detail ? [issue.detail] : []),
    ...Object.entries(issue.fields ?? {}).map(([field, value]) => {
      if (field === 'pending_reviews' && Array.isArray(value)) {
        return value.length
          ? `Pending reviews (${value.length}): ${value.join(', ')}`
          : 'Pending reviews: 0'
      }
      return `${fieldLabel(field)}: ${fieldValue(field, value)}`
    })
  ]
}

export function diagnosticSource(issue: ImportDiagnostic): string {
  const rows = issue.source_rows?.length ? issue.source_rows : issue.row == null ? [] : [issue.row]
  const linesByRow = new Map<number, number[]>()
  for (const { row, line } of issue.positions ?? []) {
    const lines = linesByRow.get(row)
    if (lines) lines.push(line)
    else linesByRow.set(row, [line])
  }
  const locations = rows.map((row) => {
    const lines = linesByRow.get(row)
    return lines?.length
      ? `${row} (${lines.length === 1 ? 'line' : 'lines'} ${lines.join(', ')})`
      : String(row)
  })
  const objects = issue.doors_objects ?? (issue.doors_object ? [issue.doors_object] : [])
  const references = objects
    .map(({ absolute_number, identifier }) =>
      [identifier, absolute_number == null ? '' : `#${absolute_number}`].filter(Boolean).join(' ')
    )
    .filter(Boolean)
  return [
    locations.length && `${locations.length === 1 ? 'Row' : 'Rows'} ${locations.join(', ')}`,
    references.length &&
      `DOORS ${references.length === 1 ? 'object' : 'objects'} ${references.join(', ')}`
  ]
    .filter(Boolean)
    .join(' · ')
}
