import { useMemo } from 'react'
import { useFirearmTraces } from '../../api/hooks'
import type { FirearmTraces } from '../../api/types'
import Chart, { type ChartOption } from '../charts/Chart'
import Panel from '../news/Panel'

const SOURCE_COLORS: Record<string, string> = {
  us_manufactured: '#38bdf8',
  us_imported: '#a78bfa',
  non_us_manufacturer: '#f59e0b',
  undetermined_origin: '#64748b',
}
const TYPE_COLORS: Record<string, string> = {
  pistol: '#38bdf8',
  revolver: '#a78bfa',
  rifle: '#f472b6',
  shotgun: '#34d399',
  other: '#64748b',
}

// Short legend names; the tooltip keeps ATF's own wording.
const SHORT: Record<string, string> = {
  us_manufactured: 'U.S.-made',
  us_imported: 'U.S.-imported',
  non_us_manufacturer: 'Non-U.S. maker',
  undetermined_origin: 'Undetermined',
}

const share = (v: number) => `${(v * 100).toFixed(1)}%`
const count = (v: number) => v.toLocaleString('en-US')
const date = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  })

type Rows = FirearmTraces['source']

/** 100% stacked bars by year: each category's share of the year's traced firearms. */
function mixChart(data: FirearmTraces, rows: Rows, colors: Record<string, string>): ChartOption {
  const years = data.years.map(String)
  return {
    grid: { left: 44, right: 8, top: 36, bottom: 24 },
    legend: { top: 0, type: 'scroll', textStyle: { fontSize: 10 } },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params: unknown) => {
        const items = params as { seriesName: string; dataIndex: number; value: number }[]
        if (!items.length) return ''
        const i = items[0].dataIndex
        const lines = items.map((p) => {
          const row = rows.find((r) => (SHORT[r.category] ?? r.label) === p.seriesName)
          return `${row?.label ?? p.seriesName}: ${share(p.value)} (${count(row?.values[i] ?? 0)})`
        })
        return [`${years[i]} · ${count(data.totals[i])} traced`, ...lines].join('<br/>')
      },
    },
    xAxis: { type: 'category', data: years },
    yAxis: {
      type: 'value',
      max: 1,
      axisLabel: { formatter: (v: number) => `${Math.round(v * 100)}%` },
    },
    series: rows.map((r) => ({
      name: SHORT[r.category] ?? r.label,
      type: 'bar',
      stack: 'mix',
      barMaxWidth: 36,
      itemStyle: { color: colors[r.category] ?? '#94a3b8' },
      data: r.values.map((v, i) => (data.totals[i] ? v / data.totals[i] : 0)),
    })),
  }
}

/**
 * Southbound firearms (IR 5): ATF's published traces of firearms recovered in Mexico, by
 * source and by type. Shares carry the analysis; counts depend on how many recoveries Mexican
 * authorities submit. Recovered firearms only: no ATF or partner operations (hard rule 4).
 */
export default function SouthboundFirearms() {
  const traces = useFirearmTraces()
  const data = traces.data
  const source = useMemo(() => (data ? mixChart(data, data.source, SOURCE_COLORS) : null), [data])
  const types = useMemo(() => (data ? mixChart(data, data.types, TYPE_COLORS) : null), [data])
  const kind = (category: string) => data?.types.find((t) => t.category === category)?.values ?? []
  const rifles = kind('rifle')
  const pistols = kind('pistol')

  return (
    <Panel
      title="Southbound firearms (IR 5)"
      aside={data ? `ATF traces · as of ${date(data.as_of)}` : undefined}
    >
      {traces.isPending && <p className="text-ink-500 text-xs">Loading…</p>}
      {traces.error && (
        <p className="text-ink-500 text-xs">
          No ATF trace edition is loaded. Save ATF&apos;s &quot;Firearms Trace Data: Mexico&quot;
          page into data/raw/atf/manual/ and run make ingest SOURCE=atf FILE=….
        </p>
      )}
      {data && source && types && (
        <>
          <p className="text-ink-400 mb-2 max-w-4xl text-xs">
            Firearms recovered in Mexico and traced by ATF, by year of recovery. The southbound
            counterpart to the drug routes above: where traced guns came from and what they were.
          </p>
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <h3 className="text-ink-300 text-[11px] font-medium">Source of traced firearms</h3>
              <Chart
                option={source}
                height={240}
                label="Traced firearms by source, share by year"
              />
            </div>
            <div>
              <h3 className="text-ink-300 text-[11px] font-medium">Firearm types</h3>
              <Chart option={types} height={240} label="Traced firearms by type, share by year" />
            </div>
          </div>

          <table className="mt-3 w-full text-xs">
            <thead className="text-ink-500 text-left">
              <tr>
                <th className="py-1 font-medium">Year</th>
                <th className="text-right font-medium">Traced</th>
                <th className="text-right font-medium">U.S.-sourced</th>
                <th className="text-right font-medium">Rifles</th>
                <th className="text-right font-medium">Pistols</th>
                {data.previous && (
                  <th className="text-right font-medium">
                    Revised since {date(data.previous.as_of)}
                  </th>
                )}
              </tr>
            </thead>
            <tbody className="text-ink-300">
              {data.years.map((y, i) => {
                const total = data.totals[i]
                const before = data.previous?.totals[String(y)]
                return (
                  <tr key={y} className="border-ink-800 border-t">
                    <td className="py-1">{y}</td>
                    <td className="text-ink-100 text-right">{count(total)}</td>
                    <td className="text-right">{share(data.us_sourced_share[i])}</td>
                    <td className="text-right">{total ? share(rifles[i] / total) : '—'}</td>
                    <td className="text-right">{total ? share(pistols[i] / total) : '—'}</td>
                    {data.previous && (
                      <td className="text-ink-400 text-right">
                        {before == null
                          ? 'new year'
                          : total === before
                            ? 'unchanged'
                            : `${total > before ? '+' : '−'}${count(Math.abs(total - before))}`}
                      </td>
                    )}
                  </tr>
                )
              })}
            </tbody>
          </table>

          <ul className="text-ink-400 mt-3 list-disc space-y-1 pl-4 text-[11px]">
            {data.caveats.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
          <p className="text-ink-500 mt-2 text-[11px]">
            {data.attribution}{' '}
            {data.url && (
              <a
                href={data.url}
                target="_blank"
                rel="noreferrer"
                className="text-sky-400 hover:underline"
              >
                Report
              </a>
            )}
          </p>
        </>
      )}
    </Panel>
  )
}
