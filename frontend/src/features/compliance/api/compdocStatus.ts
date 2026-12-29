import type { ICompDoc } from '@/features/compliance/models/compdocs'
import { todayInIstanbulIso } from '../../../shared/utils/time.ts'
import { humanizeCompdocStatus } from './compdocWorkspace.ts'
import { errorText as t } from '../../../shared/api/errorLanguage.ts'

/** The team holding a workflow stage is separate from the document's named contacts. */
export function workflowHolder(status: string) {
  switch (status) {
    case 'to_be_issued':
    case 'expected':
    case 'delayed':
    case 'to_be_updated':
    case 'to_be_updated_to_be_re-submitted':
    case 'to_be_re-submitted':
      return t('Design', 'Tasarım')
    case 'missing_target':
    case 'aw-review':
    case 'aw_review':
    case 'airworthiness_review':
    case 'unknown':
      return t('Airworthiness', 'Uçuşa elverişlilik')
    case 'authority_review':
      return t('Authority', 'Otorite')
    case 'authority_approved':
      return t('None', 'Kimsede değil')
    default:
      return '—'
  }
}

const DAY_MILLISECONDS = 86_400_000

/** Derive unissued display labels without mutating API data or stored workflow codes. */
export function withCompdocDisplayStatus(row: ICompDoc, today = new Date()) {
  const target = row.revised_target_date || row.target_date
  if (
    row.status === 'airworthiness_review' &&
    (!row.status_label || row.status_label.toLowerCase() === 'airworthiness review')
  )
    return { ...row, status_label: 'Aw Review' }
  if (row.status === 'expected')
    return { ...row, status_label: humanizeCompdocStatus(row.status, row.status_label) }
  if (row.status !== 'to_be_issued') return row
  const defaultLabel =
    !row.status_label ||
    ['to be issued', 'in design', 'in design (date missing)'].includes(
      row.status_label.toLowerCase()
    )
  if (!target) return defaultLabel ? { ...row, status_label: 'In Design (date missing)' } : row
  const inDesign = defaultLabel ? { ...row, status_label: 'In Design' } : row
  if (row.release_date && row.release_date <= todayInIstanbulIso(today)) return inDesign
  const targetDay = isoDay(target)
  if (targetDay === null) return inDesign
  const currentDay = Date.parse(todayInIstanbulIso(today))
  const overdueDays = Math.floor((currentDay - targetDay) / DAY_MILLISECONDS)
  return overdueDays > 0 ? { ...row, status: 'delayed', status_label: 'Delayed' } : inDesign
}

function isoDay(value: string): number | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value.trim())
  if (!match) return null
  const year = Number(match[1])
  const month = Number(match[2])
  const day = Number(match[3])
  const timestamp = Date.UTC(year, month - 1, day)
  const parsed = new Date(timestamp)
  return parsed.getUTCFullYear() === year &&
    parsed.getUTCMonth() === month - 1 &&
    parsed.getUTCDate() === day
    ? timestamp
    : null
}
