import { describe, expect, it } from 'vitest'
import { labelHeight, layoutSliceLabels } from '@/features/compliance/models/sliceLabels'

function layout(values: number[], width = 310) {
  const outerRadius = Math.min(310, width) / 2 - 6
  const total = values.reduce((sum, value) => sum + value, 0)
  let endAngle = -Math.PI / 2
  const arcs = values.map((value) => {
    const startAngle = endAngle
    endAngle += (2 * Math.PI * value) / (total || 1)
    return {
      x: width / 2,
      y: 155,
      startAngle,
      endAngle,
      outerRadius,
      innerRadius: outerRadius * 0.68
    }
  })
  return layoutSliceLabels(arcs, values, width, 310, (text) => text.length * 7)
}

describe('doughnut label placement', () => {
  it('keeps a fitting label inside the ring and ignores empty slices', () => {
    expect(layout([0, 0]).labels).toEqual([])
    const { labels, above, below } = layout([0, 24])
    expect(labels).toHaveLength(1)
    expect(labels[0].text).toBe('24 (%100)')
    expect(labels[0].line).toBeUndefined()
    expect(above + below).toBe(0)
  })

  it.each([146, 190, 260, 310, 460])('avoids collisions and clipping at %ipx', (width) => {
    for (const counts of [
      [25, 25, 25, 25],
      [24, 109, 1],
      [100000, ...Array(24).fill(1)],
      Array(32).fill(1)
    ]) {
      const { labels, above, below } = layout(counts, width)
      expect(labels).toHaveLength(counts.length)
      if (counts.length > 20) {
        const tiny = labels.filter((item) => item.text.startsWith('1 ('))
        expect(tiny).toHaveLength(counts.filter((value) => value === 1).length)
        expect(tiny.every((item) => item.line)).toBe(true)
        expect(above + below).toBeGreaterThan(0)
      }
      for (const [i, item] of labels.entries()) {
        expect(item.x - item.width / 2).toBeGreaterThanOrEqual(0)
        expect(item.x + item.width / 2).toBeLessThanOrEqual(width)
        expect(item.y - labelHeight / 2).toBeGreaterThanOrEqual(-above)
        expect(item.y + labelHeight / 2).toBeLessThanOrEqual(310 + below)
        for (const next of labels.slice(i + 1)) {
          expect(
            Math.abs(item.y - next.y) >= labelHeight ||
              Math.abs(item.x - next.x) >= (item.width + next.width) / 2
          ).toBe(true)
        }
      }
    }
  })
})
