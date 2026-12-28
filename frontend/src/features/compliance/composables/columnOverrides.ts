import { formatTurkishDate, formatTurkishDateTime } from '@/shared/utils/time'
import { RouterLink } from 'vue-router'
import { h, ref } from 'vue'
import { Document20Regular } from '@vicons/fluent'
import { NIcon, NEllipsis, NTag, useThemeVars, type DataTableColumns } from 'naive-ui'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import { chapterLabel, documentPanels } from '../models/documentPanels'
import { methodLabel } from '../models/moc'
import { accessibleTagColors, statusTagColors } from '@/features/compliance/api/compdocStatusColors'
import { workflowHolder } from '../api/compdocStatus'
import { humanizeCompdocStatus } from '@/features/compliance/api/compdocWorkspace'
import { useCompdocIssueColumns } from '@/features/compliance/composables/issueColumns'
import type { IssueChecks } from './issueChecks'
import type { CompdocController } from '@/features/compliance/composables/compdocController'

/** Return renderer-only overrides layered onto the server field schema. */
export function useCompdocColumnOverrides(
  store: CompdocController,
  checks: IssueChecks,
  routeFilters: () => Record<string, string>
) {
  const themeVars = useThemeVars()
  const columns = ref<DataTableColumns<ICompDoc>>([
    ...useCompdocIssueColumns(checks),
    ...(['target_date', 'revised_target_date', 'release_date'] as const).map((key) => ({
      key,
      render: (row: ICompDoc) => (row[key] ? formatTurkishDate(row[key]) : '—')
    })),
    ...(['created_at', 'updated_at'] as const).map((key) => ({
      key,
      render: (row: ICompDoc) => (row[key] ? formatTurkishDateTime(row[key]) : '—')
    })),
    {
      key: 'panel',
      render: (row) =>
        documentPanels(row)
          .map((assignment) => assignment.name)
          .filter(Boolean)
          .join(', ') ||
        store.getPanels.find((panel) => panel.id === row.panel)?.name ||
        '—'
    },
    { key: 'ata', align: 'center', render: (row) => chapterLabel(row) || '—' },
    { key: 'moc', render: methodLabel },
    { key: 'company', render: (row) => row.company || '—' },
    { key: 'status', render: (row) => renderStatus(row, themeVars.value) }
  ])

  function documentRenderer(underName: boolean, truncate: boolean) {
    return (row: ICompDoc) => {
      const line = (value: string) => (truncate ? h(NEllipsis, null, () => value) : value)
      const content = () => [
        h(NIcon, { component: Document20Regular, size: 20, 'aria-hidden': true }),
        h('span', { class: 'compdoc-identity' }, [
          h('strong', [line(row.document_name)]),
          underName && row.document_no
            ? h('span', { class: 'compdoc-number' }, [line(row.document_no)])
            : null
        ])
      ]
      if (!row.id) return h('span', { class: 'compdoc-document' }, content())
      return h(
        RouterLink,
        {
          class: 'compdoc-document',
          to: {
            name: 'compdocs',
            params: { project: store.getProjectName },
            query: { ...routeFilters(), document: row.id }
          }
        },
        content
      )
    }
  }
  return { columns, documentRenderer }
}

function renderStatus(row: ICompDoc, theme: ReturnType<typeof useThemeVars>['value']) {
  const status =
    row.status_label === 'In Design (date missing)' ? 'missing_target' : row.status || 'unknown'
  const accents: Record<string, string> = {
    to_be_issued: theme.infoColor,
    airworthiness_review: theme.warningColor,
    authority_approved: theme.successColor,
    delayed: theme.errorColor
  }
  const accent = accents[status]
  const color = accent
    ? accessibleTagColors(accent, theme.cardColor)
    : statusTagColors(status, theme.cardColor)
  const tag = h(NTag, { color, bordered: false, class: 'compdoc-status' }, () => [
    h('span', {
      class: 'compdoc-status-dot',
      style: { backgroundColor: accent || 'currentColor' }
    }),
    row.status_label || humanizeCompdocStatus(status)
  ])
  return h('div', { class: 'status-with-holder' }, [
    tag,
    h('small', { style: { color: theme.textColor2 } }, workflowHolder(row.status || 'unknown'))
  ])
}
