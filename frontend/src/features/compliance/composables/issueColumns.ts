import { h } from 'vue'
import type { DataTableColumns } from 'naive-ui'
import type { ICompDoc } from '../models/compdocs'
import CompDocIssueCell from '../components/CompDocIssueCell.vue'
import type { IssueChecks } from './issueChecks'

/** Both issue fields use the same lookup, but compare against their own recorded issue. */
export function useCompdocIssueColumns(checks: IssueChecks): DataTableColumns<ICompDoc> {
  function issueCell(documentNumber: string, expectedIssue: string) {
    const number = String(documentNumber || '').trim()
    const expected = String(expectedIssue ?? '').trim()
    const providers = checks.providers()
    if (!number || !providers.length) return expected || null
    return h(CompDocIssueCell, {
      key: number,
      number,
      expected,
      providers,
      results: checks.values.get(number),
      connecting: checks.connecting.value,
      onConnect: (provider) => void checks.connect(provider, number),
      onCheck: (provider) => void checks.checkOne(number, provider),
      // The rest of the row opens the document workspace.
      onDblclick: (event: MouseEvent) => event.stopPropagation()
    })
  }
  return [
    {
      key: 'cover_page_issue',
      align: 'center',
      render: (row) => issueCell(row.cover_page_no, row.cover_page_issue)
    },
    {
      key: 'document_no',
      render: (row) => row.document_no
    },
    {
      key: 'document_issue',
      align: 'center',
      render: (row) => issueCell(row.document_no, row.document_issue)
    }
  ]
}
