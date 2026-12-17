import type { ArcElement } from 'chart.js'

export type SliceArc = Pick<
  ArcElement,
  'x' | 'y' | 'innerRadius' | 'outerRadius' | 'startAngle' | 'endAngle'
>

export interface SliceLabel {
  text: string
  width: number
  x: number
  y: number
  line?: string
}

export const labelHeight = 18
const gap = 5
const rowHeight = labelHeight + gap
const tau = Math.PI * 2

// A horizontal label must clear both circular boundaries and both radial edges.
function fits(arc: SliceArc, x: number, y: number, width: number) {
  const half = width / 2 + 2
  const high = labelHeight / 2 + 2
  const near = Math.hypot(Math.max(0, Math.abs(x) - half), Math.max(0, Math.abs(y) - high))
  const far = Math.hypot(Math.abs(x) + half, Math.abs(y) + high)
  if (near < arc.innerRadius || far > arc.outerRadius) return false
  const span = arc.endAngle - arc.startAngle
  if (span >= tau - 1e-6) return true
  // Unwrap around the box centre so a wide slice cannot straddle its missing wedge.
  const middle = arc.startAngle + span / 2
  const delta = Math.atan2(y, x) - middle
  const offset = Math.atan2(Math.sin(delta), Math.cos(delta))
  for (const dx of [-half, half]) {
    for (const dy of [-high, high]) {
      const corner = Math.atan2(x * dy - y * dx, x * (x + dx) + y * (y + dy))
      if (Math.abs(offset + corner) > span / 2) return false
    }
  }
  return true
}

function insidePosition(arc: SliceArc, width: number) {
  const mid = (arc.startAngle + arc.endAngle) / 2
  const radius = (arc.innerRadius + arc.outerRadius) / 2
  // Prefer the midpoint. On broad slices try the flatter portions of the ring too.
  const angles = [mid, Math.PI / 2, -Math.PI / 2, 0, Math.PI]
  for (const angle of angles) {
    for (const r of [radius, arc.innerRadius + labelHeight / 2 + 3]) {
      const x = r * Math.cos(angle)
      const y = r * Math.sin(angle)
      if (fits(arc, x, y, width)) return { x: arc.x + x, y: arc.y + y }
    }
  }
}

/** Coordinates are CSS pixels relative to the original canvas, including negative y above it. */
export function layoutSliceLabels(
  arcs: SliceArc[],
  values: number[],
  width: number,
  height: number,
  measure: (text: string) => number
) {
  const total = values.reduce((sum, count) => sum + count, 0)
  const labels: SliceLabel[] = []
  const outside: SliceLabel[] = []
  arcs.forEach((arc, index) => {
    const value = values[index]
    if (!value || !total || !arc.outerRadius) return
    const text = `${value} (%${Math.round((value * 100) / total)})`
    const box = { text, width: Math.ceil(measure(text)) + 10 }
    const position = insidePosition(arc, box.width)
    if (position) {
      labels.push({ ...box, ...position })
      return
    }
    const angle = (arc.startAngle + arc.endAngle) / 2
    outside.push({
      ...box,
      x: arc.x + Math.cos(angle) * arc.outerRadius,
      y: arc.y + Math.sin(angle) * arc.outerRadius
    })
  })

  const radius = arcs[0]?.outerRadius ?? 0
  for (const direction of [-1, 1]) {
    const half = outside.filter((item) => (item.y < height / 2 ? -1 : 1) === direction)
    const boundary = height / 2 + direction * (radius + 6)
    for (const label of outsideRows(half, width, boundary, direction)) labels.push(label)
  }
  let top = 0
  let bottom = height
  for (const { y } of labels) {
    top = Math.min(top, y - rowHeight / 2)
    bottom = Math.max(bottom, y + rowHeight / 2)
  }
  return { labels, above: Math.ceil(-top), below: Math.ceil(bottom - height) }
}

// Stack from the edge towards the middle. Leaders fan into the gap between
// columns in the same order as their anchors, without passing through labels.
function outsideRows(anchors: SliceLabel[], width: number, boundary: number, direction: number) {
  const center = width / 2
  if (anchors.length === 1) {
    const [item] = anchors
    const side = item.x < center ? 1 : -1
    const end = item.x + side * 12
    const x = end + side * (item.width / 2 + 2)
    if (x >= item.width / 2 && x + item.width / 2 <= width) {
      const y = boundary + (direction * rowHeight) / 2
      return [{ ...item, x, y, line: `${item.x},${item.y} ${item.x},${y} ${end},${y}` }]
    }
  }
  const maxWidth = anchors.reduce((max, label) => Math.max(max, label.width), 0)
  const twoColumns = width >= 2 * maxWidth + 32
  return (twoColumns ? [-1, 1] : [1]).flatMap((side) => {
    const group = anchors.filter((item) => !twoColumns || (item.x < center ? -1 : 1) === side)
    group.sort((a, b) => side * (b.x - a.x))
    const edge = side === 1 ? width - maxWidth - gap : maxWidth + gap
    const space = twoColumns ? Math.abs(edge - center) : edge
    return group.map((item, i) => {
      const lane = edge - (side * space * (i + 1)) / (group.length + 1)
      const y = boundary + direction * (20 + rowHeight * i)
      const x = edge + side * (item.width / 2 + 2)
      const line = `${item.x},${item.y} ${item.x},${boundary} ${lane},${boundary + direction * 12} ${lane},${y} ${edge},${y}`
      return { ...item, x, y, line }
    })
  })
}
