import { useMemo, useState } from 'react'
import { useRoleTotals } from '../../api/hooks'
import type { RoleTotals as RoleTotalsData } from '../../api/types'
import { compact, eventMarkLine, PARTNER_COLORS } from '../../lib/trade'
import Chart, { type ChartOption } from '../charts/Chart'
import Panel from '../news/Panel'
import MirrorTable from './MirrorTable'

const INPUT =
  'border-ink-700 bg-ink-800 text-ink-100 rounded border px-2 py-1 text-xs focus:border-sky-500 focus:outline-none'

/** Roles worth totalling across codes, each with the IR it serves (PLAN.md decision 23). */
const ROLES: { role: string; label: string }[] = [
  { role: 'drone_component', label: 'Drone components (IR 8)' },
  { role: 'firearm', label: 'Firearms (IR 5)' },
  { role: 'ammunition', label: 'Ammunition (IR 5)' },
  { role: 'mining_hardware', label: 'Crypto-mining hardware (IR 9)' },
  { role: 'precursor', label: 'Precursor chemicals (IR 4)' },
  { role: 'essential', label: 'Essential chemicals (IR 4)' },
]

function roleChart(r: RoleTotalsData): ChartOption {
  const years = r.years.map(String)
  return {
    grid: { left: 64, right: 16, top: 40, bottom: 28 },
    legend: { top: 0, type: 'scroll' },
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v: unknown) => (v == null ? '—' : compact(Number(v), r.unit)),
    },
    xAxis: { type: 'category', data: years },
    yAxis: { type: 'value', axisLabel: { formatter: (v: number) => compact(v, r.unit) } },
    series: r.imports_by_partner.map((s, i) => ({
      name: s.name,
      type: 'bar',
      stack: 'role',
      barMaxWidth: 28,
      itemStyle: { color: PARTNER_COLORS[i % PARTNER_COLORS.length] },
      data: s.values,
      ...(i === 0 ? { markLine: eventMarkLine(r.events, years, 'year') } : {}),
    })),
  }
}

/**
 * Mexico's imports by origin summed over one role's HS codes, with the codes that carry the
 * total and the mirror comparison. Drone components answer IR 8's procurement question at
 * country level only: most of the trade is ordinary goods.
 */
export default function RoleTotals() {
  const [role, setRole] = useState('drone_component')
  const [measure, setMeasure] = useState<'usd' | 'kg'>('usd')
  const params = useMemo(() => ({ measure }), [measure])
  const q = useRoleTotals(role, params)
  const r = q.data
  const option = useMemo(() => (r ? roleChart(r) : null), [r])
  const total = r ? r.by_code.reduce((sum, c) => sum + c.total, 0) : 0

  return (
    <Panel
      title="Imports by origin for a whole role"
      aside={
        <span className="flex gap-2">
          <select
            aria-label="Role"
            value={role}
            onChange={(e) => setRole(e.target.value)}
            className={INPUT}
          >
            {ROLES.map((x) => (
              <option key={x.role} value={x.role}>
                {x.label}
              </option>
            ))}
          </select>
          <select
            aria-label="Role measure"
            value={measure}
            onChange={(e) => setMeasure(e.target.value as 'usd' | 'kg')}
            className={INPUT}
          >
            <option value="usd">Value (USD)</option>
            <option value="kg">Net weight (kg)</option>
          </select>
        </span>
      }
    >
      {q.isPending && <p className="text-ink-500 text-xs">Loading…</p>}
      {q.error && <p className="text-xs text-rose-300">Could not load the role totals.</p>}
      {r && r.years.length === 0 && (
        <p className="text-ink-500 text-xs">Mexico reports no imports under these codes.</p>
      )}
      {r && option && r.years.length > 0 && (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1fr_22rem]">
          <div>
            <Chart
              option={option}
              height={280}
              label={`Mexico's imports by origin and year, summed over the ${r.role} codes`}
            />
            <p className="text-ink-500 mt-1 text-[11px]">
              Codes that name the item only.{' '}
              {r.partial_years.length > 0 &&
                `Partial year (Mexico has not filed all months): ${r.partial_years.join(', ')}. `}
              Source: UN Comtrade.
            </p>
          </div>
          <div className="space-y-3">
            <div>
              <h3 className="text-ink-500 mb-1 text-[11px] font-semibold uppercase">
                Which codes carry the total
              </h3>
              <ul className="space-y-0.5 text-xs">
                {r.by_code.map((c) => (
                  <li key={c.hs_code} className="text-ink-300 flex justify-between gap-2">
                    <span className="truncate">
                      <span className="text-ink-100 font-mono">{c.hs_code}</span>{' '}
                      {c.names.join('; ')}
                    </span>
                    <span className="text-ink-500 shrink-0">
                      {total ? `${Math.round((100 * c.total) / total)}%` : '—'}
                    </span>
                  </li>
                ))}
              </ul>
              <p className="text-ink-500 mt-1 text-[11px]">
                Large shares from general-purpose goods (batteries, motors, cable) mean the total
                mostly reflects ordinary trade; read the item-specific codes on their own.
              </p>
            </div>
            <div>
              <h3 className="text-ink-500 mb-1 text-[11px] font-semibold uppercase">
                Mirror comparison (USD)
              </h3>
              <MirrorTable gaps={r.mirror} />
            </div>
            <ul className="text-ink-500 list-disc space-y-1 pl-4 text-[11px]">
              {r.notices.slice(1).map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </Panel>
  )
}
