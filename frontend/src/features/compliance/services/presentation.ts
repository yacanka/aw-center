import { formatTurkishDate, formatTurkishDateTime } from '@/shared/utils/time'
import type { DashboardAnalytics, PresentationData } from '../models/compdocDashboard'
import { delayedCount, panelHealth, scheduleVariance } from '../models/executive'
import {
  panelSections,
  presentationSections,
  type PresentationOptions,
  type PresentationSection
} from '../models/presentation'
import { qualityRules } from '../models/qualityRules'
import { burndown, distributions, methods } from './presentationCharts'
import {
  label,
  presentationLayout,
  print,
  rect,
  type PresentationLayout
} from './presentationLayout'

function overview(
  layout: PresentationLayout,
  title: string,
  scope: DashboardAnalytics,
  panel?: string
) {
  const { page, t } = layout
  const slide = page(title, panel)
  const variance = scheduleVariance(scope)
  const count = Math.abs(variance)
  const documents = count === 1 ? '1 document' : count + ' documents'
  const status =
    variance === 0
      ? t('On schedule', 'Plana uygun')
      : variance > 0
        ? t(documents + ' ahead of schedule', 'Planın ' + count + ' belge ilerisinde')
        : t(documents + ' behind schedule', 'Planın ' + count + ' belge gerisinde')
  const items = [
    [t('Total', 'Toplam'), scope.total],
    [t('Actual', 'Gerçekleşen'), scope.publication.issued.total],
    [t('Approved', 'Onaylanan'), scope.performance.approved.filled],
    [t('Remaining', 'Kalan'), scope.publication.not_issued.total],
    [t('Delayed', 'Geciken'), delayedCount(scope)]
  ] as const
  items.forEach(([name, value], i) => {
    const x = 0.56 + 2.47 * i
    rect(slide, print.soft, x, 1.63, 2.32, 1.55)
    label(slide, name, x + 0.17, 1.78, 2, 0.38, 15, print.muted)
    label(
      slide,
      String(value),
      x + 0.17,
      2.19,
      2,
      0.78,
      31,
      i === 4 && value ? print.red : print.ink,
      true
    )
  })
  label(slide, status, 0.56, 3.54, 12.2, 0.68, 24, variance < 0 ? print.red : print.green, true)
  const metrics = [scope.performance.scheduled, scope.performance.actual]
  metrics.forEach(({ filled }, i) => {
    const y = 4.57 + i * 0.91
    label(
      slide,
      i ? t('Actual', 'Gerçekleşen') : t('Planned', 'Planlanan'),
      0.56,
      y,
      2.14,
      0.45,
      15,
      print.ink,
      true
    )
    rect(slide, print.soft, 2.79, y + 0.08, 8.45, 0.29)
    if (filled && scope.total)
      rect(
        slide,
        i ? print.accent : print.muted,
        2.79,
        y + 0.08,
        (8.45 * filled) / scope.total,
        0.29
      )
    label(slide, String(filled), 11.36, y, 1.4, 0.45, 16, print.ink, true, 'right')
  })
}

function projectTables(
  layout: PresentationLayout,
  options: PresentationOptions,
  { summary }: PresentationData
) {
  const { table, t } = layout
  const tr = options.language === 'tr'
  const title = (key: PresentationSection) => presentationSections[key][tr ? 1 : 0]
  if (options.sections.includes('health')) {
    const healthLabels = {
      green: t('On track', 'Yolunda'),
      yellow: t('Attention', 'Dikkat'),
      red: t('Critical', 'Kritik'),
      empty: '—'
    }
    table(
      title('health'),
      [
        'Panel',
        t('Total', 'Toplam'),
        t('Actual', 'Gerçekleşen'),
        t('Open', 'Kalan'),
        t('Delayed', 'Geciken'),
        '%',
        t('High risk', 'Yüksek risk'),
        t('Health', 'Durum')
      ],
      [3.27, 1.08, 1.08, 1.08, 1.2, 1, 1.48, 2.01],
      summary.panel_groups.map(({ panel, analytics: a }) => {
        const health = panelHealth(a)
        const delay = delayedCount(a)
        const ratio = a.total
          ? ((100 * delay) / a.total).toLocaleString(tr ? 'tr-TR' : 'en-GB', {
              maximumFractionDigits: 2
            })
          : '—'
        return {
          cells: [
            panel,
            a.total,
            a.publication.issued.total,
            a.publication.not_issued.total,
            delay,
            ratio,
            a.risk.counts.high + a.risk.counts.very_high,
            healthLabels[health]
          ].map(String),
          accent: print[health]
        }
      })
    )
  }
  if (options.sections.includes('risks')) {
    const levels = { very_high: t('Very high', 'Çok yüksek'), high: t('High', 'Yüksek') }
    const critical = summary.risk.priorities
      .filter((item) => item.level === 'very_high' || item.level === 'high')
      .slice(0, 10)
    table(
      title('risks'),
      [t('Document', 'Belge'), 'Panel', 'ATA', t('Score', 'Puan'), t('Level', 'Seviye')],
      [5.6, 2.4, 1.6, 1, 1.6],
      critical.map((r) => ({
        cells: [
          r.document_name,
          r.panel,
          r.ata,
          String(r.score),
          r.level === 'high' ? levels.high : levels.very_high
        ],
        accent: print.red
      }))
    )
  }
  if (options.sections.includes('quality')) {
    const labels = {
      critical: t('Critical', 'Kritik'),
      warning: t('Warning', 'Uyarı'),
      information: t('Information', 'Bilgi'),
      unchecked: t('Unable to check', 'Kontrol edilemedi')
    }
    const palette = {
      critical: print.red,
      warning: print.yellow,
      information: print.accent,
      unchecked: print.muted
    }
    const rules = qualityRules.filter((r) => summary.data_quality[r.key] > 0)
    table(
      title('quality'),
      [t('Code', 'Kod'), t('Check', 'Kontrol'), t('Count', 'Adet'), t('Severity', 'Önem')],
      [1.1, 7.3, 1.2, 2.6],
      rules.map((r) => ({
        cells: [
          r.code,
          r[options.language],
          String(summary.data_quality[r.key]),
          labels[r.severity]
        ],
        accent: palette[r.severity]
      })),
      undefined,
      t('No findings', 'Bulgu yok')
    )
  }
}

/** Build a single Widescreen file exclusively from one project snapshot. */
export async function buildPresentation(
  data: PresentationData,
  options: PresentationOptions,
  signal: AbortSignal
) {
  const { summary } = data
  const layout = presentationLayout(
    options,
    summary.project,
    formatTurkishDateTime(summary.generated_at)
  )
  const { table, t, pptx } = layout
  const title = (key: PresentationSection) =>
    presentationSections[key][options.language === 'tr' ? 1 : 0]
  const show = (key: PresentationSection) => options.sections.includes(key)
  signal.throwIfAborted()
  if (show('summary')) overview(layout, title('summary'), summary)
  if (show('timeline')) burndown(layout, title('timeline'), summary, summary)
  if (show('distribution')) distributions(layout, title('distribution'), summary)
  if (show('methods')) methods(layout, title('methods'), summary)
  projectTables(layout, options, data)

  const panels = panelSections.some(show) ? summary.panel_groups : []
  for (const panel of panels) {
    if (options.panelIds && !options.panelIds.includes(panel.id)) continue
    // Yield between panels so a user can cancel a large export or switch projects.
    await new Promise((resolve) => setTimeout(resolve, 0))
    signal.throwIfAborted()
    if (show('panels'))
      overview(layout, t('Panel summary', 'Panel özeti'), panel.analytics, panel.panel)
    if (show('panelCharts'))
      burndown(layout, title('timeline'), summary, panel.analytics, panel.panel)
    if (show('overdue')) {
      const records = data.overdue
        .filter((r) => r.panel_ids.includes(panel.id))
        .sort((a, b) => b.days - a.days)
      table(
        title('overdue'),
        [
          t('Document no.', 'Belge no'),
          t('Document', 'Belge'),
          'ATA',
          t('Target', 'Hedef'),
          t('Days late', 'Gecikme (gün)')
        ],
        [2, 5.45, 1.5, 1.58, 1.67],
        records.map((r) => ({
          cells: [
            r.document_no,
            r.document_name,
            r.ata,
            formatTurkishDate(r.target_date),
            String(r.days)
          ],
          accent: print.red
        })),
        panel.panel,
        t('No delayed documents', 'Geciken belge yok')
      )
    }
    if (show('assignments')) {
      const rows = data.can_view_assignments
        ? data.assignments.filter((a) => a.panel_id === panel.id)
        : []
      table(
        title('assignments'),
        ['ATA', 'CVE'],
        [4.2, 8],
        rows.map((r) => ({ cells: [r.ata || t('Panel-wide', 'Panel geneli'), r.name] })),
        panel.panel,
        data.can_view_assignments
          ? t('No assignments', 'Atama yok')
          : t('Assignments unavailable', 'Atamalar görüntülenemiyor')
      )
    }
  }
  signal.throwIfAborted()
  const bytes = (await pptx.write({ outputType: 'arraybuffer', compression: true })) as ArrayBuffer
  return new Blob([bytes], {
    type: 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
  })
}
