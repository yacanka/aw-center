import { describe, expect, it } from 'vitest'
import { fitsPng } from '@/features/compliance/models/dashboardPng'

describe('dashboard PNG size limits', () => {
  it('checks each scaled edge before allocating a canvas', () => {
    expect(fitsPng(800, 500, 3)).toBe(true)
    expect(fitsPng(8192, 20, 2)).toBe(true)
    expect(fitsPng(8192.1, 20, 2)).toBe(false)
    expect(fitsPng(20, 8192.1, 2)).toBe(false)
    expect(fitsPng(0, 400, 3)).toBe(false)
  })

  it('allows the smaller download only when it fits the pixel budget', () => {
    expect(fitsPng(2000, 4000, 3)).toBe(false)
    expect(fitsPng(2000, 4000, 2)).toBe(true)
    expect(fitsPng(2000, 4000.1, 2)).toBe(false)
  })
})
