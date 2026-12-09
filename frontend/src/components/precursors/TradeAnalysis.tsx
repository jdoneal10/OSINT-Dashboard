import { useMemo } from 'react'
import type { PrecursorAnalysis } from '../../api/types'
import { compact, eventMarkLine, PARTNER_COLORS, pct, points } from '../../lib/trade'
import Chart, { type ChartOption } from '../charts/Chart'
import Panel from '../news/Panel'
import EventList from './EventList'
import MirrorTable from './MirrorTable'

const MIN_QUARTERS = 8

function sharesChart(a: PrecursorAnalysis): ChartOption {
  const o = a.origin
  return {
    grid: { left: 48, right: 16, top: 40, bottom: 48 },
    legend: { top: 0, type: 'scroll' },
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v: unknown) => (v == null ? '—' : pct(Number(v))),
    },
    dataZoom: [{ type: 'slider', height: 14, bottom: 8 }],
    xAxis: { type: 'category', data: o.quarters },
    yAxis: { type: 'value', max: 1, axisLabel: { formatter: (v: number) => pct(v) } },
    series: o.shares.map((s, i) => ({
      name: s.name,
      type: 'line',
      stack: 'share',
      areaStyle: { opacity: 0.35 },
      symbol: 'none',
      lineStyle: { width: 1 },
      itemStyle: { color: PARTNER_COLORS[i % PARTNER_COLORS.length] },
      data: s.values,
      ...(i === 0 ? { markLine: eventMarkLine(a.events, o.quarters, 'quarter') } : {}),
    })),
  }
}

function unitValueChart(a: PrecursorAnalysis): ChartOption {
  const u = a.unit_values
  return {
    grid: { left: 64, right: 16, top: 40, bottom: 28 },
    legend: { top: 0, type: 'scroll' },
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v: unknown) => (v == null ? '—' : compact(Number(v), 'USD/kg')),
    },
    xAxis: { type: 'category', data: u.years.map(String) },
    yAxis: { type: 'log', axisLabel: { formatter: (v: number) => compact(v, 'USD/kg') } },
    series: u.yearly.map((s, i) => ({
      name: s.name,
      type: 'line',
      connectNulls: true,
      symbolSize: 5,
      itemStyle: { color: PARTNER_COLORS[i % PARTNER_COLORS.length] },
      data: s.values,
    })),
  }
}

/**
 * Comtrade analytics for one HS code (ADR 0019 amendment 1): who supplies Mexico and how that
 * shifts, what partners report that Mexico does not, prices far from the code's norm, and the
 * cited policy events. Every flag is a cue to examine.
 */
export default function TradeAnalysis({ analysis: a }: { analysis: PrecursorAnalysis }) {
  const shares = useMemo(() => sharesChart(a), [a])
  const prices = useMemo(() => unitValueChart(a), [a])
  const o = a.origin
  const u = a.unit_values
  const median = u.median_usd_per_kg

  return (
    <>
      <Panel title="Origin shifts" aside="share of Mexico's reported imports, by quarter">
        {o.quarters.length === 0 ? (
          <p className="text-ink-500 text-xs">Mexico reports no imports under this code.</p>
        ) : (
          <>
            <Chart
              option={shares}
              height={260}
              label={`Share of Mexico's imports under HS ${a.hs_code} by origin and quarter`}
            />
            {o.quarters.length < MIN_QUARTERS ? (
              <p className="text-ink-500 mt-1 text-xs">
                Too few quarters with imports ({o.quarters.length}) to test for shifts.
              </p>
            ) : o.changes.length === 0 ? (
              <p className="text-ink-500 mt-1 text-xs">
                No lasting shift of ten points or more in any origin&apos;s share (
                {o.tested.join(', ') || 'no origin above 5%'} tested).
              </p>
            ) : (
              <ul className="mt-2 space-y-1 text-xs">
                {o.changes.map((c) => {
                  const d = o.displacements.find(
                    (x) => x.partner === c.partner && x.quarter === c.quarter,
                  )
                  return (
                    <li key={`${c.partner}-${c.quarter}`} className="text-ink-300">
                      <span className="text-ink-500">{c.quarter}</span> ·{' '}
                      <span className="text-ink-100">{c.partner}</span> share {pct(c.before)} →{' '}
                      {pct(c.after)} ({points(c.after - c.before)})
                      {d && (
                        <span className="text-ink-400">
                          ; rose at the same time:{' '}
                          {d.gains.map((g) => `${g.partner} ${points(g.rise)}`).join(', ')}
                        </span>
                      )}
                    </li>
                  )
                })}
              </ul>
            )}
            <p className="text-ink-500 mt-1 text-[11px]">
              Quarters with no imports are left out. A fall in one origin with a rise in another may
              be re-routing, a change of supplier or a change of declared code. Dotted lines: cited
              policy events.
            </p>
          </>
        )}
      </Panel>

      <Panel title="Mirror gaps by year" aside="USD · six mirror partners">
        <MirrorTable gaps={a.mirror} />
        <p className="text-ink-500 mt-1 text-[11px]">
          Import values include freight and insurance, so a ratio a little above 1 is normal.
          Highlighted: Mexico records under half of what the partner reports (partner total at least
          $100K). Mexico may file the goods under other codes or withhold them as confidential; a
          gap is a cue to examine, not evidence of diversion.
        </p>
      </Panel>

      <Panel
        title="Unit values"
        aside={median == null ? 'no priced lots' : `code median ${compact(median, 'USD/kg')}`}
      >
        {u.rows === 0 ? (
          <p className="text-ink-500 text-xs">No import lots of a tonne or more to price.</p>
        ) : (
          <>
            <Chart
              option={prices}
              height={200}
              label={`Median USD per kilogram by origin and year under HS ${a.hs_code}`}
            />
            {u.outliers.length > 0 ? (
              <table className="mt-2 w-full text-xs">
                <thead className="text-ink-500 text-left">
                  <tr>
                    <th className="py-1 font-medium">Month</th>
                    <th className="font-medium">Origin</th>
                    <th className="text-right font-medium">Weight</th>
                    <th className="text-right font-medium">USD/kg</th>
                    <th className="text-right font-medium">× median</th>
                  </tr>
                </thead>
                <tbody className="text-ink-300">
                  {u.outliers.map((v) => (
                    <tr key={`${v.period}-${v.partner}`} className="border-ink-800 border-t">
                      <td className="py-1">{v.period}</td>
                      <td>{v.partner}</td>
                      <td className="text-right">{compact(v.kg, 'kg')}</td>
                      <td className="text-right">{compact(v.usd_per_kg, 'USD/kg')}</td>
                      <td className="text-right">
                        {median ? (v.usd_per_kg / median).toPrecision(2) : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="text-ink-500 mt-1 text-xs">
                No lot priced far from the rest ({u.rows} lots of a tonne or more).
              </p>
            )}
            <p className="text-ink-500 mt-1 text-[11px]">
              Listed: lots priced far from this code&apos;s other lots (robust z-score of 3.5 or
              more). A different grade or product, a misdeclared good, or a recording error.
            </p>
          </>
        )}
      </Panel>

      <Panel title="Policy events" aside="cited; dates marked on the charts">
        <EventList events={a.events} />
      </Panel>
    </>
  )
}
