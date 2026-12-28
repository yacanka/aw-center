import { getApiErrorCode, RequestError } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'

export type WorkbookIssues = {
  rowCount: number
  issues: { row: number; column: string; reason: 'required' | 'invalid' }[]
}

/** The API sends the first 20 cell locations. Never use a compacted item index as an Excel row. */
export function workbookIssues(error: unknown): WorkbookIssues | undefined {
  if (getApiErrorCode(error) !== 'JIRA_WORKBOOK_ROWS_INVALID') return
  const payload = error as { response?: { data?: { errors?: unknown } }; errors?: unknown }
  const errors =
    error instanceof RequestError
      ? error.errors
      : (payload.response?.data?.errors ?? payload.errors)
  if (!errors || typeof errors !== 'object') return
  const { row_count, issues } = errors as { row_count: unknown; issues: unknown }
  if (
    typeof row_count !== 'number' ||
    !Number.isSafeInteger(row_count) ||
    row_count < 1 ||
    !Array.isArray(issues) ||
    !issues.length ||
    issues.length > 20
  )
    return
  const cells: WorkbookIssues['issues'] = []
  for (const cell of issues) {
    if (
      !cell ||
      !Number.isSafeInteger(cell.row) ||
      cell.row < 2 ||
      typeof cell.column !== 'string' ||
      !cell.column.trim() ||
      cell.column.length > 200 ||
      !['required', 'invalid'].includes(cell.reason)
    )
      return
    cells.push({ row: cell.row, column: cell.column, reason: cell.reason })
  }
  return { rowCount: row_count, issues: cells }
}

export function workbookSummary({ rowCount, issues }: WorkbookIssues) {
  const first = issues[0]
  const affected = rowCount === 1 ? '1 row needs correction.' : `${rowCount} rows need correction.`
  const missing = first.reason === 'required'
  const rows = [...new Set(issues.map((cell) => String(cell.row)))]
  const sameColumn =
    rows.length === rowCount &&
    rowCount > 1 &&
    rowCount <= 5 &&
    issues.every((cell) => cell.column === first.column && cell.reason === first.reason)
  if (sameColumn) {
    const hint = errorText(
      `${missing ? 'Fill in' : 'Check'} “${first.column}” on rows ${new Intl.ListFormat('en').format(rows)} of the first worksheet.`,
      `İlk sayfada ${new Intl.ListFormat('tr').format(rows)}. satırlardaki “${first.column}” ${missing ? 'alanını doldurun' : 'değerlerini kontrol edin'}.`
    )
    return { detail: errorText(affected, `${rowCount} satırda düzeltme gerekiyor.`), hint }
  }
  const hint = errorText(
    `${missing ? 'Enter a value' : 'Check the value'} in “${first.column}” on row ${first.row} of the first worksheet.`,
    `İlk sayfada ${first.row}. satırdaki “${first.column}” ${missing ? 'alanını doldurun' : 'değerini kontrol edin'}.`
  )
  return { detail: errorText(affected, `${rowCount} satırda düzeltme gerekiyor.`), hint }
}
