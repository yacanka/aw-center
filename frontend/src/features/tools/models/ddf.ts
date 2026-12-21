interface DdfMetadata {
  project: string
  doc_name: string
  doc_no: string
  doc_issue: string
  date: string
  commentor: string
  path?: string | null
}

/** Legacy JSON may predate validation. Only validated table rows are editable. */
export interface IDdf extends DdfMetadata {
  id: number
  comments: unknown
  comment_types: unknown
  comments_revision: string
}

export type DdfComment = [number: string, section: string, text: string, ...columns: string[]]
export type DdfDraft = DdfMetadata & { comments: DdfComment[] }
export type DdfChanges = Partial<DdfDraft> & { comments_revision?: string }

export function createComment(): DdfComment {
  return ['', '', '', '']
}

function isComment(row: unknown): row is DdfComment {
  return Array.isArray(row) && row.length >= 3 && row.every((cell) => typeof cell === 'string')
}

export function isCommentTable(value: unknown): value is DdfComment[] {
  return Array.isArray(value) && value.every(isComment)
}

/** The old editor emitted a generated date plus the four input values as numeric keys. */
function legacyComment(row: unknown): DdfComment | null {
  if (!row || typeof row !== 'object' || Array.isArray(row)) return null
  const fields = row as Record<string, unknown>
  if (typeof fields.date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(fields.date)) return null
  if (
    Object.entries(fields).some(
      ([key, value]) => !/^(date|[0-3])$/.test(key) || typeof value !== 'string'
    )
  )
    return null
  return [
    String(fields[0] ?? ''),
    String(fields[1] ?? ''),
    String(fields[2] ?? ''),
    String(fields[3] ?? '')
  ]
}

/** Never omit an unrecognized row or discard extra columns from a Word import. */
export function commentRows(value: unknown): DdfComment[] | null {
  if (!Array.isArray(value)) return null
  const rows: DdfComment[] = []
  for (const row of value) {
    const cells = isComment(row) ? row : legacyComment(row)
    if (!cells) return null
    rows.push(cells)
  }
  return rows
}

export function canAssess(record: IDdf): boolean {
  return (
    isCommentTable(record.comments) &&
    record.comments.length > 0 &&
    record.comments.every((row) => row[2].trim().length > 0)
  )
}

export function classifications(record: IDdf): string[] {
  const types = record.comment_types
  return isCommentTable(record.comments) &&
    Array.isArray(types) &&
    types.length === record.comments.length &&
    types.every((item) => typeof item === 'string')
    ? types
    : []
}

export function commentPreview(record: IDdf): string[] {
  const rows = commentRows(record.comments)
  if (!rows) return ['This document contains an unsupported comment format.']
  const types = classifications(record)
  return rows.map((row, index) => (types[index] ? `[${types[index]}] ${row[2]}` : row[2]))
}

/** A form owns its rows and never includes server-derived classifications. */
export function ddfDraft(record?: IDdf): DdfDraft {
  return {
    project: record?.project ?? '',
    doc_name: record?.doc_name ?? '',
    doc_no: record?.doc_no ?? '',
    doc_issue: record?.doc_issue ?? '',
    date: (record?.date ?? '').replace(/^(\d{2})\.(\d{2})\.(\d{4})$/, '$3-$2-$1'),
    commentor: record?.commentor ?? '',
    path: record?.path ?? '',
    comments: (commentRows(record?.comments) ?? []).map((row) => [...row])
  }
}

export function changedDdfFields(record: IDdf, draft: DdfDraft): DdfChanges {
  const original = ddfDraft(record)
  const fields = [
    'project',
    'doc_name',
    'doc_no',
    'doc_issue',
    'date',
    'commentor',
    'path'
  ] as const
  const changes: DdfChanges = Object.fromEntries(
    fields.filter((name) => draft[name] !== original[name]).map((name) => [name, draft[name]])
  )
  if (JSON.stringify(original.comments) !== JSON.stringify(draft.comments)) {
    changes.comments = draft.comments
    changes.comments_revision = record.comments_revision
  }
  return changes
}
