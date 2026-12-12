import { describe, expect, it } from 'vitest'
import type { TradeEvent } from '../api/types'
import { compact, eventKey, eventMarkLine, points } from './trade'

const event = (date: string, title: string): TradeEvent => ({
  slug: title.toLowerCase(),
  date,
  country: 'MEX',
  title,
  summary: '',
  sources: [],
})

describe('trade helpers', () => {
  it('puts an event date in the chart category for each granularity', () => {
    expect(eventKey('2023-05-04', 'year')).toBe('2023')
    expect(eventKey('2023-05-04', 'month')).toBe('2023-05')
    expect(eventKey('2023-05-04', 'quarter')).toBe('2023-Q2')
    expect(eventKey('2025-11-10', 'quarter')).toBe('2025-Q4')
  })

  it('marks only events inside the charted periods', () => {
    const line = eventMarkLine(
      [event('2008-06-13', 'Old'), event('2023-05-04', 'Reform')],
      ['2022', '2023', '2024'],
      'year',
    )
    expect(line.data.map((d) => d.xAxis)).toEqual(['2023'])
    expect(line.data[0].label.formatter).toBe('Reform')
  })

  it('formats values and share changes', () => {
    expect(compact(1500, 'USD')).toBe('$1.5K')
    expect(compact(2.5, 'USD/kg')).toBe('$2.5/kg')
    expect(compact(2000, 'kg')).toBe('2K kg')
    expect(points(-0.234)).toBe('−23 pts')
    expect(points(0.18)).toBe('+18 pts')
  })
})
