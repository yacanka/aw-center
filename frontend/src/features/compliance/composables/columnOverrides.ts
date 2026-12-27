import { formatTurkishDate, formatTurkishDateTime } from '@/shared/utils/time'
import { RouterLink } from 'vue-router'
import { h, ref } from 'vue'
import { NTag, useThemeVars, type DataTableColumns } from 'naive-ui'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import { chapterLabel, documentPanels } from '../models/documentPanels'
import { statusTagColors } from '@/features/compliance/api/compdocStatusColors'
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
    {
      key: 'document_name',
      render: (row) =>
        row.id
          ? h(
              RouterLink,
              {
                to: {
                  name: 'compdocs',
                  params: { project: store.getProjectName },
                  query: { ...routeFilters(), document: row.id }
                }
              },
              () => row.document_name
            )
          : row.document_name
    },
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
    { key: 'ata', render: (row) => chapterLabel(row) || '—' },
    { key: 'company', render: (row) => row.company || '—' },
    { key: 'status', render: (row) => renderStatus(row, themeVars.value.cardColor) }
  ])
  return { columns }
}

function renderStatus(row: ICompDoc, surface: string) {
  const status = String(row.status || 'unknown')
  const colors = statusTagColors(
    row.status_label === 'In Design (date missing)' ? 'missing_target' : status,
    surface
  )
  return h(
    NTag,
    {
      color: colors,
      bordered: false
    },
    () => row.status_label || humanizeCompdocStatus(status)
  )
}
