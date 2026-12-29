import type { ICompDoc } from '@/features/compliance/models/compdocs'

export interface CompdocOption {
  value: string
  label: string
}

export interface StatusColorSet {
  color: string
  color25: string
  color50: string
  color75: string
}

const design = colorSet('#ffc000')
const awReview = colorSet('#91ead2')

export const statusColors: Record<string, StatusColorSet> = {
  to_be_issued: design,
  expected: colorSet('#94a3b8'),
  unknown: colorSet('#94a3b8'),
  missing_target: colorSet('#64748b'),
  airworthiness_review: awReview,
  'aw-review': awReview,
  aw_review: awReview,
  'to_be_re-submitted': design,
  to_be_updated: design,
  'to_be_updated_to_be_re-submitted': design,
  authority_review: colorSet('#e98960'),
  authority_approved: colorSet('#92d050'),
  delayed: colorSet('#FFC7CE')
}

export const mocOptions: CompdocOption[] = [
  ...Array.from({ length: 10 }, (_, value) => ({ value: String(value), label: String(value) })),
  { value: 'M', label: 'M' }
]

const EMPTY_COMPDOC: ICompDoc = {
  document_name: '',
  company: '',
  panel: null,
  panel_name: '',
  signature_panel: [],
  ata: null,
  cover_page_no: '',
  cover_page_issue: '',
  document_no: '',
  document_issue: '',
  responsible: '',
  cat: null,
  moc: null,
  moc_values: [],
  mom_no: '',
  requirements: [],
  status_flow: [],
  status: '',
  target_date: null,
  revised_target_date: null,
  release_date: null,
  notes: '',
  authority_sharing_number: '',
  created_time: '',
  history: []
}

/** Create a complete editable compliance-document draft with isolated arrays. */
export function createEmptyCompdoc(): ICompDoc {
  return {
    ...EMPTY_COMPDOC,
    moc_values: [],
    signature_panel: [],
    requirements: [],
    status_flow: [],
    history: []
  }
}

function colorSet(color: string): StatusColorSet {
  return { color, color25: `${color}40`, color50: `${color}80`, color75: `${color}bf` }
}
