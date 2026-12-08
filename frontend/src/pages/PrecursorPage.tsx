import { useMemo, useState } from 'react'
import { usePrecursorCodes, usePrecursorTrade } from '../api/hooks'
import type { PrecursorCode, PrecursorTrade } from '../api/types'
import Chart, { type ChartOption } from '../components/charts/Chart'
import Panel from '../components/news/Panel'
import { quantity } from '../lib/format'

const INPUT =
  'border-ink-700 bg-ink-800 text-ink-100 rounded border px-2 py-1 text-xs focus:border-sky-500 focus:outline-none'

/** Watchlist roles in display order (PLAN.md decision 23 ties each to an IR). */
const ROLE_GROUPS: { roles: string[]; label: string; ir: string }[] = [
  { roles: ['precursor', 'pre_precursor'], label: 'Precursor chemicals', ir: 'IR 4' },
  { roles: ['essential'], label: 'Essential chemicals and solvents', ir: 'IR 4' },
  { roles: ['drone_component'], label: 'Drone components', ir: 'IR 8' },
  { roles: ['mining_hardware'], label: 'Crypto-mining hardware', ir: 'IR 9' },
  { roles: ['firearm', 'ammunition'], label: 'Firearms and ammunition', ir: 'IR 5' },
]

const PARTNER = '#38bdf8 #a78bfa #f59e0b #34d399 #f472b6 #94a3b8 #64748b'.split(' ')

function compact(v: number, unit: string): string {
  const n = Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(v)
  return unit === 'USD' ? `$${n}` : `${n} kg`
}

function tradeChart(t: PrecursorTrade): ChartOption {
  return {
    grid: { left: 64, right: 16, top: 48, bottom: 48 },
    legend: { top: 0, type: 'scroll' },
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v: unknown) => (v == null ? '—' : compact(Number(v), t.unit)),
    },
    dataZoom: [{ type: 'slider', height: 14, bottom: 8 }],
    xAxis: { type: 'category', data: t.periods },
    yAxis: {
      type: 'value',
      axisLabel: { formatter: (v: number) => compact(v, t.unit) },
    },
    series: [
      ...t.imports_by_partner.map((s, i) => ({
        name: `${s.name} (Mexico reports)`,
        type: 'bar',
        stack: 'mx',
        barMaxWidth: 18,
        itemStyle: { color: PARTNER[i % PARTNER.length] },
        data: s.values,
      })),
      ...t.mirror.map((s) => ({
        name: s.name,
        type: 'line',
        symbolSize: 5,
        lineStyle: { type: 'dashed' },
        data: s.values,
      })),
    ],
  }
}

function Badge({ tone, children }: { tone: 'sky' | 'amber' | 'ink' | 'rose'; children: string }) {
  const cls = {
    sky: 'bg-sky-500/15 text-sky-300',
    amber: 'bg-amber-500/15 text-amber-300',
    rose: 'bg-rose-500/15 text-rose-300',
    ink: 'bg-ink-700 text-ink-300',
  }[tone]
  return <span className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${cls}`}>{children}</span>
}

function CodeRow({
  code,
  active,
  onSelect,
}: {
  code: PrecursorCode
  active: boolean
  onSelect: () => void
}) {
  const names = code.items.map((i) => i.name)
  return (
    <li>
      <button
        type="button"
        onClick={onSelect}
        aria-pressed={active}
        className={`w-full rounded px-2 py-1.5 text-left ${active ? 'bg-ink-700' : 'hover:bg-ink-800'}`}
      >
        <div className="flex items-baseline gap-2">
          <span className="text-ink-100 font-mono text-xs">{code.hs_code}</span>
          <span className="text-ink-300 truncate text-xs">
            {names.slice(0, 2).join('; ')}
            {names.length > 2 ? ` +${names.length - 2}` : ''}
          </span>
        </div>
        <div className="mt-1 flex flex-wrap gap-1">
          {code.hs_specific ? (
            <Badge tone="sky">names the item</Badge>
          ) : (
            <Badge tone="ink">basket code</Badge>
          )}
          {code.mirror_gap && <Badge tone="amber">mirror only</Badge>}
          {!code.mexico_reports && !code.mirror_gap && <Badge tone="ink">no trade reported</Badge>}
        </div>
      </button>
    </li>
  )
}

/**
 * Precursor panel (IR 4; ADR 0019): UN Comtrade trade for each watchlist HS code, Mexico's
 * reported imports beside what partners report exporting to Mexico, and recent precursor
 * seizures. Country-level trends only: no ports, no importers.
 */
export default function PrecursorPage() {
  const codes = usePrecursorCodes()
  const [selected, setSelected] = useState<string | null>(null)
  const [measure, setMeasure] = useState<'usd' | 'kg'>('usd')
  const [by, setBy] = useState<'year' | 'month'>('year')
  const all = useMemo(() => codes.data ?? [], [codes.data])
  const code = all.find((c) => c.hs_code === selected) ?? all[0]
  const params = useMemo(() => ({ hs: code?.hs_code, measure, by }), [code, measure, by])
  const trade = usePrecursorTrade(params, Boolean(code))
  const t = trade.data
  const option = useMemo(() => (t ? tradeChart(t) : null), [t])
  const hasTrade = t ? t.imports_by_partner.length > 0 || t.mirror.length > 0 : false

  return (
    <div className="h-full overflow-y-auto px-6 py-4">
      <div className="mx-auto max-w-7xl space-y-4">
        <header>
          <h1 className="text-ink-100 text-lg font-semibold">Precursors and procured goods</h1>
          <p className="text-ink-500 max-w-4xl text-xs">
            Monthly trade for each watchlist HS code (IR 4; PLAN.md decision 23): Mexico&apos;s
            reported imports by origin, and what China, India and the United States report exporting
            to Mexico. Source: UN Comtrade. Trends, not ports or importers.
          </p>
        </header>

        {codes.error && <p className="text-rose-300 text-xs">Could not load the watchlist.</p>}

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[22rem_1fr]">
          <Panel title="Watchlist HS codes" aside={`${all.length} codes`}>
            <div className="max-h-[70vh] space-y-3 overflow-y-auto pr-1">
              {ROLE_GROUPS.map((g) => {
                const rows = all.filter((c) => c.roles.some((r) => g.roles.includes(r)))
                if (!rows.length) return null
                return (
                  <div key={g.label}>
                    <h3 className="text-ink-500 mb-1 text-[11px] font-semibold uppercase">
                      {g.label} · {g.ir}
                    </h3>
                    <ul className="space-y-0.5">
                      {rows.map((c) => (
                        <CodeRow
                          key={c.hs_code}
                          code={c}
                          active={c.hs_code === code?.hs_code}
                          onSelect={() => setSelected(c.hs_code)}
                        />
                      ))}
                    </ul>
                  </div>
                )
              })}
            </div>
          </Panel>

          <div className="space-y-4">
            {code && (
              <Panel
                title={`HS ${code.hs_code}`}
                aside={
                  code.hs_specific ? 'subheading names the item' : 'basket code: mostly other goods'
                }
              >
                <ul className="space-y-1 text-xs">
                  {code.items.map((i) => (
                    <li key={i.slug} className="text-ink-300">
                      <span className="text-ink-100">{i.name}</span>
                      {i.cas_number && <span className="text-ink-500"> · CAS {i.cas_number}</span>}
                      {i.control_status && (
                        <span className="text-ink-500"> · {i.control_status}</span>
                      )}
                      {i.notes && <span className="text-ink-500"> · {i.notes}</span>}
                    </li>
                  ))}
                </ul>
                {code.mirror_gap && (
                  <p className="mt-2 rounded bg-amber-500/10 px-2 py-1 text-[11px] text-amber-200">
                    Mirror only: {code.mirror_reports.join(', ')} report exports to Mexico under
                    this code, and Mexico reports no imports. A cue to examine, not evidence of
                    diversion: Mexico may file the goods under other codes or withhold them.
                  </p>
                )}
              </Panel>
            )}

            <Panel
              title="Trade with Mexico"
              aside={
                <span className="flex gap-2">
                  <select
                    aria-label="Measure"
                    value={measure}
                    onChange={(e) => setMeasure(e.target.value as 'usd' | 'kg')}
                    className={INPUT}
                  >
                    <option value="usd">Value (USD)</option>
                    <option value="kg">Net weight (kg)</option>
                  </select>
                  <select
                    aria-label="Period"
                    value={by}
                    onChange={(e) => setBy(e.target.value as 'year' | 'month')}
                    className={INPUT}
                  >
                    <option value="year">By year</option>
                    <option value="month">By month</option>
                  </select>
                </span>
              }
            >
              {trade.isPending && <p className="text-ink-500 text-xs">Loading…</p>}
              {t && !hasTrade && (
                <p className="text-ink-500 py-10 text-center text-xs">
                  No trade reported under this code by Mexico or the mirror partners.
                </p>
              )}
              {option && hasTrade && (
                <Chart
                  option={option}
                  height={320}
                  label={`Trade under HS ${t?.hs_code}: Mexico-reported imports by partner and partner-reported exports`}
                />
              )}
              <p className="text-ink-500 mt-1 text-[11px]">
                Bars: Mexico&apos;s reported imports by origin. Dashed lines: partner-reported
                exports to Mexico. Source: UN Comtrade.
              </p>
            </Panel>

            {t && t.gaps.length > 0 && (
              <Panel title="Mirror comparison by year" aside={t.unit}>
                <table className="w-full text-xs">
                  <thead className="text-ink-500 text-left">
                    <tr>
                      <th className="py-1 font-medium">Year</th>
                      <th className="font-medium">Partner</th>
                      <th className="text-right font-medium">Mexico reports importing</th>
                      <th className="text-right font-medium">Partner reports exporting</th>
                    </tr>
                  </thead>
                  <tbody className="text-ink-300">
                    {t.gaps.map((g) => (
                      <tr key={`${g.year}-${g.partner}`} className="border-ink-800 border-t">
                        <td className="py-1">{g.year}</td>
                        <td>{g.partner}</td>
                        <td className="text-right">
                          {g.mexico_reported == null ? '—' : compact(g.mexico_reported, t.unit)}
                        </td>
                        <td className="text-right">
                          {g.partner_reported == null ? '—' : compact(g.partner_reported, t.unit)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Panel>
            )}

            <Panel title="Recent precursor seizures" aside="each seizure counted once">
              {t && t.seizures.length === 0 && (
                <p className="text-ink-500 text-xs">No precursor seizures recorded yet.</p>
              )}
              <ul className="space-y-1 text-xs">
                {t?.seizures.map((s) => (
                  <li key={s.id} className="text-ink-300">
                    <span className="text-ink-500">{s.date}</span> · {s.substance}
                    {s.quantity != null && ` · ${quantity(s.quantity, s.unit)}`}
                    {s.state && <span className="text-ink-500"> · {s.state}</span>}
                  </li>
                ))}
              </ul>
            </Panel>

            {t && (
              <Panel title="Caveats">
                <ul className="text-ink-400 list-disc space-y-1 pl-4 text-[11px]">
                  {t.notices.map((n) => (
                    <li key={n}>{n}</li>
                  ))}
                </ul>
              </Panel>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
