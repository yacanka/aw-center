import PptxGenJS from 'pptxgenjs'
import { getCompdocChartColors } from '../api/compdocChartTheme'
import type { PresentationOptions } from '../models/presentation'

const chart = getCompdocChartColors('light')
// Fixed print colors follow the dashboard's light chart theme, independent of screen mode.
export const print = {
  ink: chart.text.slice(1),
  muted: chart.muted.slice(1),
  paper: 'FFFFFF',
  accent: '2563EB',
  dark: '172A46',
  soft: 'F0F5FB',
  grid: 'D8E2F0',
  green: '12714D',
  red: 'B42318',
  yellow: '945100',
  empty: chart.muted.slice(1)
}
const fontFace = 'Calibri'
const width = 12.2
const margin = 0.56
export type Slide = PptxGenJS.Slide

// XML 1.0 disallows embedded control characters, including in PowerPoint metadata.
export function text(value: string) {
  return value.replace(/[\p{Cc}\p{Cs}\uFFFE\uFFFF]/gu, ' ').trim()
}

export function label(
  slide: Slide,
  value: string,
  x: number,
  y: number,
  w: number,
  h: number,
  fontSize: number,
  color = print.ink,
  bold = false,
  align: PptxGenJS.HAlign = 'left'
) {
  slide.addText(text(value), {
    x,
    y,
    w,
    h,
    margin: 0,
    fontFace,
    fontSize,
    color,
    bold,
    align,
    valign: 'middle',
    fit: 'shrink',
    paraSpaceAfter: 0
  })
}

export function rect(slide: Slide, color: string, x: number, y: number, w: number, h: number) {
  slide.addShape('rect', { x, y, w, h, fill: { color }, line: { transparency: 100 } })
}

type Row = { cells: string[]; accent?: string }

// A single document may have 100 ATA codes. Continue a very long cell across rows
// without breaking a code or losing the document identity on continuation slides.
function splitCells(row: Row, capacity: number[]) {
  const columns = row.cells.map((value, i) => {
    const chunks: string[] = []
    const limit = 10 * capacity[i]
    let rest = Array.from(text(value))
    while (rest.length > limit) {
      const boundary = rest.slice(0, limit).lastIndexOf(' ')
      const n = boundary > limit / 2 ? boundary + 1 : limit
      chunks.push(rest.slice(0, n).join('').trim())
      rest = rest.slice(n)
    }
    return [...chunks, rest.join('')]
  })
  return Array.from({ length: Math.max(...columns.map((parts) => parts.length)) }, (_, i) => ({
    cells: columns.map((parts) => (parts.length === 1 ? parts[0] : (parts[i] ?? ''))),
    accent: row.accent
  }))
}

// Budget rows by wrapped text lines, keeping each record and the header together.
function pages(rows: Row[], widths: number[]) {
  const result: Array<{ rows: Row[]; heights: number[] }> = []
  const capacity = widths.map((w) => Math.max(1, Math.floor((w - 0.2) * 8)))
  let remaining = 0
  for (const row of rows.flatMap((r) => splitCells(r, capacity))) {
    const lines = Math.max(
      1,
      ...row.cells.map((cell, i) => Math.ceil(Array.from(cell).length / capacity[i]))
    )
    const height = 0.18 + lines * 0.26
    if (remaining < height) {
      result.push({ rows: [], heights: [0.52] })
      remaining = 4.74
    }
    const page = result[result.length - 1]
    page.rows.push(row)
    page.heights.push(height)
    remaining -= height
  }
  return result
}

export function presentationLayout(options: PresentationOptions, project: string, date: string) {
  const pptx = new PptxGenJS()
  pptx.layout = 'LAYOUT_WIDE'
  pptx.author = 'AW Center'
  pptx.company = 'AW Center'
  pptx.title = text(options.title)
  pptx.theme = { headFontFace: fontFace, bodyFontFace: fontFace }
  const t = (en: string, tr: string) => (options.language === 'tr' ? tr : en)
  let number = 1
  const cover = pptx.addSlide()
  cover.background = { color: print.dark }
  rect(cover, print.accent, margin, 1.96, 1.1, 0.08)
  label(cover, 'AW CENTER', margin, 0.54, width, 0.4, 18, print.paper, true)
  label(cover, options.title, margin, 2.25, width, 2.08, 44, print.paper, true)
  label(cover, project, margin, 4.7, width, 0.68, 25, print.paper)
  label(cover, date, margin, 6.48, width, 0.4, 16, print.paper)
  function page(title: string, scope?: string) {
    const slide = pptx.addSlide()
    label(
      slide,
      scope || t('Project overview', 'Proje özeti'),
      margin,
      0.23,
      width,
      0.34,
      14,
      print.accent,
      true
    )
    label(slide, title, margin, 0.6, width, 0.66, 30, print.ink, true)
    rect(slide, print.grid, margin, 6.94, width, 0.014)
    label(slide, 'AW Center   /   ' + project, margin, 7.02, 8, 0.25, 11, print.muted, true)
    label(
      slide,
      date + '     /     ' + ++number,
      8.65,
      7.02,
      4.1,
      0.25,
      11,
      print.muted,
      false,
      'right'
    )
    return slide
  }

  function table(
    title: string,
    headers: string[],
    widths: number[],
    rows: Row[],
    scope?: string,
    empty = t('No records', 'Kayıt bulunamadı')
  ) {
    if (!rows.length) {
      label(page(title, scope), empty, margin, 2.65, width, 1, 23, print.muted, false, 'center')
      return
    }
    const parts = pages(rows, widths)
    parts.forEach((part, i) => {
      const slide = page(
        title + (parts.length > 1 ? '   ·   ' + (i + 1) + '/' + parts.length : ''),
        scope
      )
      const header = headers.map((name) => ({
        text: name,
        options: { bold: true, color: print.paper, fill: { color: print.dark } }
      }))
      const body = part.rows.map((row, index) =>
        row.cells.map((cell, col) => {
          const accent = col === row.cells.length - 1 ? row.accent : undefined
          return {
            text: cell || '—',
            options: {
              bold: Boolean(accent),
              color: accent || print.ink,
              fill: { color: index % 2 ? print.soft : print.paper }
            }
          }
        })
      )
      slide.addTable([header, ...body], {
        x: margin,
        y: 1.48,
        w: width,
        colW: widths,
        rowH: part.heights,
        autoPage: false,
        fontFace,
        fontSize: 13,
        margin: [0.04, 0.08, 0.04, 0.08],
        border: { color: print.grid, pt: 0.5 },
        valign: 'middle'
      })
    })
  }
  return { pptx, page, table, t }
}
export type PresentationLayout = ReturnType<typeof presentationLayout>
