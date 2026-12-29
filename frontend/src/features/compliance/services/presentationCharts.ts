import { Chart } from 'chart.js'
import { createTimelineChartOptions } from '../api/compdocChartAxisOptions'
import { ensureCompdocChartsRegistered } from '../api/compdocChartTheme'
import {
  createTimelineChartData,
  createStatusChartRows,
  createCatChartRows,
  createDistributionRows,
  type StatusChartRow
} from '../api/compdocChartData'
import type { CompDocDashboardSummary, DashboardAnalytics } from '../models/compdocDashboard'
import { label, print, text, type PresentationLayout, type Slide } from './presentationLayout'

/** Reuse the dashboard's stepped chart and date axis at twice screen resolution. */
export function burndown(
  layout: PresentationLayout,
  title: string,
  summary: CompDocDashboardSummary,
  analytics: DashboardAnalytics,
  panel?: string
) {
  const { page, t } = layout
  const { timeline, total } = analytics
  const slide = page(title, panel)
  if (!total) {
    label(
      slide,
      t('No documents', 'Belge bulunamadı'),
      0.56,
      2.65,
      12.2,
      1,
      23,
      print.muted,
      false,
      'center'
    )
    return
  }
  ensureCompdocChartsRegistered()
  const canvas = document.createElement('canvas')
  canvas.width = 1120
  canvas.height = 476
  const data = createTimelineChartData(timeline, total)
  const targets = summary.certification_targets
  const milestone = (date: string | undefined | null, color: string) =>
    date ? { date, color, surface: '#' + print.paper } : undefined
  const options = createTimelineChartOptions('light', timeline.today[0]?.x, total, undefined, {
    tc: milestone(targets?.tc_date, '#' + print.green),
    stc: milestone(targets?.stc_date, '#' + print.accent)
  })
  const labels = [
    t('Planned', 'Planlanan'),
    t('Actual', 'Gerçekleşen'),
    t('Revised plan', 'Revize plan')
  ]
  data.datasets.forEach((set, index) => {
    set.label = labels[index]
  })
  const axis = options.scales?.y?.title
  if (axis) axis.text = t('Remaining documents', 'Kalan belge sayısı')
  const annotations = options.plugins?.annotation?.annotations
  if (annotations && !Array.isArray(annotations) && 'today' in annotations) {
    const today = annotations.today
    if (
      today &&
      'label' in today &&
      today.label &&
      typeof today.label === 'object' &&
      'content' in today.label
    )
      today.label.content = t('Today', 'Bugün')
  }
  const chart = new Chart(canvas, {
    type: 'line',
    data,
    options: { ...options, responsive: false, animation: false, events: [], devicePixelRatio: 2 }
  })
  try {
    slide.addImage({
      data: chart.toBase64Image(),
      x: 0.56,
      y: 1.44,
      w: 12.2,
      h: 5.18,
      altText: title
    })
  } finally {
    chart.destroy()
    canvas.width = canvas.height = 0
  }
}

const colors = [print.accent, '0D9488', 'D97706', '7C3AED', 'EA580C', '0284C7', '475569', '059669']
const turkishLabels = new Map([
  ['In Design', 'Tasarımda'],
  ['In design', 'Tasarımda'],
  ['In Design (date missing)', 'Tasarımda (tarih eksik)'],
  ['Delayed', 'Gecikmiş'],
  ['To be Updated', 'Güncellenecek'],
  ['Aw Review', 'AW incelemesinde'],
  ['To be Re-Submitted', 'Yeniden sunulacak'],
  ['Authority Review', 'Otorite incelemesinde'],
  ['Authority Approved', 'Otorite onaylı'],
  ['Unknown', 'Bilinmiyor']
])

/** Native charts keep the distribution editable, including the underlying PowerPoint data. */
function distribution(
  layout: PresentationLayout,
  slide: Slide,
  title: string,
  rows: StatusChartRow[],
  x: number
) {
  const { pptx, t } = layout
  label(slide, title, x, 1.42, 5.86, 0.5, 19, print.ink, true, 'center')
  if (!rows.length) {
    label(
      slide,
      t('No documents', 'Belge bulunamadı'),
      x,
      3,
      5.86,
      0.5,
      16,
      print.muted,
      false,
      'center'
    )
    return
  }
  const dense = rows.length > 9 || rows.some((r) => r.label.length > 32)
  slide.addChart(
    pptx.ChartType.doughnut,
    [
      {
        name: title,
        labels: rows.map((row) => text(row.label) + '  ·  ' + row.count),
        values: rows.map((row) => row.count)
      }
    ],
    {
      x,
      y: 2.08,
      w: 5.86,
      h: 4.58,
      holeSize: 64,
      showLegend: !dense,
      legendPos: 'b',
      legendFontSize: 13,
      chartColors: rows.map((r) => r.color.replace('#', '')),
      legendColor: print.ink
    }
  )
  if (dense)
    layout.table(
      title,
      [t('Category', 'Kategori'), t('Count', 'Adet'), '%'],
      [8.2, 2, 2],
      rows.map((r) => ({ cells: [r.label, String(r.count), String(r.percentage)] }))
    )
}

export function distributions(
  layout: PresentationLayout,
  title: string,
  summary: CompDocDashboardSummary
) {
  const { t, page } = layout
  const slide = page(title)
  const statuses = createStatusChartRows(
    summary.chart_status_counts,
    summary.statuses,
    '#' + print.muted
  )
  for (const row of statuses) row.label = t(row.label, turkishLabels.get(row.label) ?? row.label)
  distribution(layout, slide, t('Document status', 'Belge durumu'), statuses, 0.56)
  const categories = createCatChartRows(summary.cat_counts, colors, print.muted)
  for (const row of categories) if (!row.value) row.label = t('Unspecified', 'Belirtilmemiş')
  distribution(layout, slide, 'CAT', categories, 6.88)
}

export function methods(layout: PresentationLayout, title: string, analytics: DashboardAnalytics) {
  const { pptx, t, page } = layout
  const slide = page(title)
  const rows = createDistributionRows(analytics.unissued_moc_counts, colors, print.muted)
  if (!rows.length) {
    label(
      slide,
      t('No unissued documents', 'Yayınlanmamış belge yok'),
      0.56,
      3,
      12.2,
      1,
      20,
      print.muted,
      false,
      'center'
    )
    return
  }
  const names = rows.map(({ value }) =>
    value === 'M'
      ? t('M · Details unknown', 'M · Ayrıntı bilinmiyor')
      : value
        ? 'MoC ' + value
        : t('Unspecified', 'Belirtilmemiş')
  )
  const max = Math.ceil(Math.max(...rows.map((r) => r.count)) * 1.2)
  slide.addChart(
    pptx.ChartType.bar,
    [{ name: title, labels: names, values: rows.map((row) => row.count) }],
    {
      x: 0.56,
      y: 1.44,
      w: 12.2,
      h: 4.65,
      barDir: 'bar',
      showValue: true,
      dataLabelPosition: 'outEnd',
      valAxisMinVal: 0,
      valAxisMaxVal: max,
      valAxisMajorUnit: Math.ceil(max / 6),
      showLegend: false,
      chartColors: [print.accent],
      catAxisLabelFontSize: 13,
      dataLabelFormatCode: '0',
      dataLabelColor: print.ink
    }
  )
  label(
    slide,
    t(
      'A document with multiple methods appears once per method.',
      'Birden fazla yöntemi olan belge her yöntemde bir kez sayılır.'
    ),
    0.56,
    6.24,
    12.2,
    0.42,
    14,
    print.muted
  )
}
