import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'
import { useRouteFamilies, useRouteIndicator } from '../api/hooks'
import type { RouteIndicator } from '../api/types'
import Chart, { type ChartOption } from '../components/charts/Chart'
import Panel from '../components/news/Panel'
import SouthboundFirearms from '../components/routes/SouthboundFirearms'
import StrategicNodes from '../components/routes/StrategicNodes'
import { pct, points } from '../lib/trade'

const INPUT =
  'border-ink-700 bg-ink-800 text-ink-100 rounded border px-2 py-1 text-xs focus:border-sky-500 focus:outline-none'

const COLORS = '#38bdf8 #a78bfa #f59e0b #34d399 #f472b6 #fb7185 #2dd4bf #facc15'.split(' ')
const OTHER = '#64748b'
const SHOWN = 8 // nodes drawn on their own; the rest are summed as REST
const REST = 'Smaller nodes'
const DEFAULT_FAMILY = 'cbp-seizures-ports'
const METHOD_FAMILIES = ['news-seizure-methods', 'news-seizure-concealment']
const SHORT_SERIES = 12 // months

type Measure = 'events' | 'weight'

const month = (iso: string) => iso.slice(0, 7)

function series(ind: RouteIndicator, measure: Measure) {
  const pick = (n: RouteIndicator['nodes'][number]) =>
    measure === 'weight' && n.weight_shares ? n.weight_shares : n.shares
  const ranked = [...ind.nodes].sort((a, b) => {
    const mean = (n: typeof a) => pick(n).reduce<number>((s, v) => s + (v ?? 0), 0)
    return mean(b) - mean(a)
  })
  const shown = ranked.slice(0, SHOWN).map((n) => ({ name: n.name, values: pick(n) }))
  const rest = ranked.slice(SHOWN)
  if (rest.length) {
    shown.push({
      name: REST, // not "Other": the conveyance list has its own "Other" method
      values: ind.months.map((_, i) => {
        const vals = rest.map((n) => pick(n)[i])
        return vals.every((v) => v == null) ? null : vals.reduce<number>((s, v) => s + (v ?? 0), 0)
      }),
    })
  }
  return shown
}

function sharesChart(ind: RouteIndicator, measure: Measure): ChartOption {
  const months = ind.months.map(month)
  const names = Object.fromEntries(ind.nodes.map((n) => [n.slug, n.name]))
  const lines = series(ind, measure)
  const bars = months.length < SHORT_SERIES // a few months: bars, so no trend is drawn between them
  return {
    grid: { left: 48, right: 16, top: 48, bottom: 48 },
    legend: { top: 0, type: 'scroll' },
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v: unknown) => (v == null ? '—' : pct(Number(v))),
    },
    dataZoom: [{ type: 'slider', height: 14, bottom: 8 }],
    xAxis: { type: 'category', data: months },
    yAxis: { type: 'value', max: 1, axisLabel: { formatter: (v: number) => pct(v) } },
    series: lines.map((s, i) => ({
      name: s.name,
      stack: 'share',
      ...(bars
        ? { type: 'bar', barMaxWidth: 48 }
        : { type: 'line', areaStyle: { opacity: 0.35 }, symbol: 'none', lineStyle: { width: 1 } }),
      itemStyle: { color: s.name === REST ? OTHER : COLORS[i % COLORS.length] },
      data: s.values,
      ...(i === 0 && ind.changes.length
        ? {
            markLine: {
              silent: true,
              symbol: 'none',
              lineStyle: { color: '#fbbf24', type: 'dotted', width: 1 },
              data: ind.changes.map((c) => ({
                xAxis: month(c.month),
                label: {
                  formatter: names[c.node] ?? c.node,
                  position: 'insideEndTop',
                  fontSize: 9,
                  color: '#fbbf24',
                },
              })),
            },
          }
        : {}),
    })),
  }
}

function totalsChart(ind: RouteIndicator): ChartOption {
  return {
    grid: { left: 56, right: 16, top: 12, bottom: 24 },
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'category', data: ind.months.map(month) },
    yAxis: {
      type: 'value',
      axisLabel: {
        formatter: (v: number) =>
          Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(v),
      },
    },
    series: [
      {
        name: ind.family.unit,
        type: 'bar',
        barMaxWidth: 10,
        itemStyle: { color: '#475569' },
        data: ind.totals,
      },
    ],
  }
}

/**
 * Route indicators (PLAN.md decision 21): each node's share of a TCO-side flow by month, with
 * change points and the nodes that rose when one fell. Shares, not counts; nothing here
 * infers where security forces are (hard rule 4), and why a share moved is the analyst's call.
 */
export default function RoutesPage() {
  const families = useRouteFamilies()
  const [params, setParams] = useSearchParams()
  const [measure, setMeasure] = useState<Measure>('events')
  const all = useMemo(() => families.data ?? [], [families.data])
  const family = all.find((f) => f.slug === params.get('family')) ?? all.find((f) => f.slug === DEFAULT_FAMILY) ?? all[0] // prettier-ignore
  const group =
    family && family.groups.includes(params.get('group') ?? '')
      ? (params.get('group') as string)
      : family?.groups[0]
  const query = useMemo(() => ({ family: family?.slug, group }), [family, group])
  const indicator = useRouteIndicator(query, Boolean(family && group))
  const ind = indicator.data
  const hasWeight = Boolean(ind?.nodes.some((n) => n.weight_shares))
  const shown: Measure = hasWeight ? measure : 'events'
  const shares = useMemo(() => (ind ? sharesChart(ind, shown) : null), [ind, shown])
  const totals = useMemo(() => (ind ? totalsChart(ind) : null), [ind])
  const names = useMemo(
    () => Object.fromEntries((ind?.nodes ?? []).map((n) => [n.slug, n.name])),
    [ind],
  )
  const short = Boolean(ind && ind.family.slug.startsWith('news-')) // news began 2026-11-11
  const methods = Boolean(ind && METHOD_FAMILIES.includes(ind.family.slug))
  const untested = (ind?.nodes ?? []).filter((n) => !n.tested).map((n) => n.name)

  const select = (key: 'family' | 'group', value: string) => {
    const next = new URLSearchParams(params)
    next.set(key, value)
    if (key === 'family') next.delete('group')
    setParams(next, { replace: true })
  }

  return (
    <div className="h-full overflow-y-auto px-6 py-4">
      <div className="mx-auto max-w-7xl space-y-4">
        <header>
          <h1 className="text-ink-100 text-lg font-semibold">Route indicators</h1>
          <p className="text-ink-500 max-w-4xl text-xs">
            Each node&apos;s share of a TCO-side flow by month (PLAN.md decision 21): CBP seizures
            and encounters by field office or sector, armed-group attacks on state forces by state,
            and news-reported seizures and smuggling methods. Below them, the southbound flow:
            firearms recovered in Mexico and traced by ATF. Shares, not counts, because counts track
            enforcement effort and media attention. Change points are statistical cues; why a share
            moved is the analyst&apos;s call. No security-force positions, checkpoints or patrols
            are tracked (hard rule 4).
          </p>
        </header>

        {families.error && (
          <p className="text-xs text-rose-300">Could not load the route families.</p>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Family"
            value={family?.slug ?? ''}
            onChange={(e) => select('family', e.target.value)}
            className={INPUT}
          >
            {all.map((f) => (
              <option key={f.slug} value={f.slug}>
                {f.label}
              </option>
            ))}
          </select>
          {family && family.groups.length > 1 && (
            <select
              aria-label="Group"
              value={group}
              onChange={(e) => select('group', e.target.value)}
              className={INPUT}
            >
              {family.groups.map((g) => (
                <option key={g} value={g}>
                  {family.group_names[g] ?? g}
                </option>
              ))}
            </select>
          )}
          {hasWeight && (
            <select
              aria-label="Share of"
              value={measure}
              onChange={(e) => setMeasure(e.target.value as Measure)}
              className={INPUT}
            >
              <option value="events">Share of seizure events</option>
              <option value="weight">Share of seizure weight</option>
            </select>
          )}
        </div>

        <Panel
          title={methods ? 'Share of stated methods' : 'Share of flow by node'}
          aside={ind ? `${ind.nodes.length} nodes · ${ind.months.length} months` : undefined}
        >
          {indicator.isPending && <p className="text-ink-500 text-xs">Loading…</p>}
          {indicator.error && (
            <p className="text-xs text-rose-300">Could not load this indicator.</p>
          )}
          {ind && ind.months.length === 0 && (
            <p className="text-ink-500 py-10 text-center text-xs">No data for this selection.</p>
          )}
          {ind && shares && ind.months.length > 0 && (
            <>
              <Chart
                option={shares}
                height={320}
                label={`${ind.family.label}${group && group !== 'all' ? `, ${family?.group_names[group]}` : ''}: share by node and month`}
              />
              {totals && (
                <Chart option={totals} height={110} label={`Monthly total, ${ind.family.unit}`} />
              )}
              <p className="text-ink-500 mt-1 text-[11px]">
                Upper: each node&apos;s share of the month&apos;s total
                {shown === 'weight' ? ' (seizure weight; change points are tested on events)' : ''}.
                Lower: the monthly total in {ind.family.unit}
                {methods ? ' that state a method' : ''}. Dotted lines: change points.
              </p>
              {methods && ind.notices[1] && (
                <p className="mt-1 rounded bg-amber-500/10 px-2 py-1 text-[11px] text-amber-200">
                  {ind.notices[1]}
                </p>
              )}
            </>
          )}
        </Panel>

        {ind && ind.months.length > 0 && (
          <Panel title="Change points" aside={`${ind.changes.length} found`}>
            {short ? (
              <p className="text-ink-500 text-xs">
                News collection began 2026-11-11, so this series is too short for change points. It
                shows the current mix and builds history.
              </p>
            ) : ind.changes.length === 0 ? (
              <p className="text-ink-500 text-xs">
                No lasting shift in any tested node&apos;s share.
              </p>
            ) : (
              <table className="w-full text-xs">
                <thead className="text-ink-500 text-left">
                  <tr>
                    <th className="py-1 font-medium">Month</th>
                    <th className="font-medium">Node</th>
                    <th className="text-right font-medium">Before</th>
                    <th className="text-right font-medium">After</th>
                    <th className="text-right font-medium">Shift</th>
                    <th className="pl-4 font-medium">Rose at the same time</th>
                  </tr>
                </thead>
                <tbody className="text-ink-300">
                  {ind.changes.map((c) => {
                    const d = ind.displacements.find(
                      (x) => x.node === c.node && x.month === c.month,
                    )
                    return (
                      <tr key={`${c.node}-${c.month}`} className="border-ink-800 border-t">
                        <td className="py-1">{month(c.month)}</td>
                        <td className="text-ink-100">{names[c.node] ?? c.node}</td>
                        <td className="text-right">{pct(c.before)}</td>
                        <td className="text-right">{pct(c.after)}</td>
                        <td
                          className={`text-right ${c.delta < 0 ? 'text-rose-300' : 'text-emerald-300'}`}
                        >
                          {points(c.delta)}
                        </td>
                        <td className="text-ink-400 pl-4">
                          {d && d.gains.length
                            ? d.gains.map(([n, g]) => `${names[n] ?? n} ${points(g)}`).join(', ')
                            : c.delta < 0
                              ? 'none above threshold'
                              : ''}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            )}
            {!short && untested.length > 0 && (
              <p className="text-ink-500 mt-2 text-[11px]">
                Not tested (mean share under 2%): {untested.join(', ')}.
              </p>
            )}
          </Panel>
        )}

        {ind && (
          <Panel title="Method and caveats">
            <p className="text-ink-400 text-[11px]">{ind.method}</p>
            <ul className="text-ink-400 mt-2 list-disc space-y-1 pl-4 text-[11px]">
              {ind.notices.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          </Panel>
        )}

        <SouthboundFirearms />
        <StrategicNodes />
      </div>
    </div>
  )
}
