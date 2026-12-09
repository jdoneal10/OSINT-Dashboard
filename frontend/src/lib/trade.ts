import type { TradeEvent } from '../api/types'

/** Partner colours for trade charts, in rank order; "Other" takes the last. */
export const PARTNER_COLORS = '#38bdf8 #a78bfa #f59e0b #34d399 #f472b6 #94a3b8 #64748b'.split(' ')

export function compact(v: number, unit: string): string {
  const n = Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(v)
  if (unit === 'USD') return `$${n}`
  if (unit === 'USD/kg') return `$${n}/kg`
  return `${n} kg`
}

export const pct = (v: number) => `${Math.round(v * 100)}%`
export const points = (v: number) => `${v >= 0 ? '+' : '−'}${Math.round(Math.abs(v) * 100)} pts`

export type Granularity = 'year' | 'quarter' | 'month'

/** The chart category an event date falls in: "2023", "2023-Q2" or "2023-05". */
export function eventKey(date: string, by: Granularity): string {
  const [y, m] = date.split('-')
  if (by === 'year') return y
  if (by === 'month') return `${y}-${m}`
  return `${y}-Q${Math.floor((Number(m) - 1) / 3) + 1}`
}

/**
 * ECharts markLine for the cited policy events that fall inside the chart's categories.
 * Attach it to one series; events outside the period range are left off.
 */
export function eventMarkLine(events: TradeEvent[], categories: string[], by: Granularity) {
  const shown = new Set(categories)
  const data = events
    .map((e) => ({ key: eventKey(e.date, by), e }))
    .filter(({ key }) => shown.has(key))
    .map(({ key, e }) => ({
      xAxis: key,
      name: `${e.date} ${e.title}`,
      label: { formatter: e.title, position: 'insideEndTop', fontSize: 9, color: '#fbbf24' },
    }))
  return {
    silent: true,
    symbol: 'none',
    lineStyle: { color: '#fbbf24', type: 'dotted', width: 1 },
    data,
  }
}
