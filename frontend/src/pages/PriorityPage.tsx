import { useEffect, useMemo, useState } from 'react'
import { Link, NavLink, useParams, useSearchParams } from 'react-router'
import {
  useAoi,
  useClaimActions,
  useClaims,
  useEventList,
  useEventPoints,
  usePriorityElectricity,
  usePriorityUxs,
} from '../api/hooks'
import { API_BASE } from '../api/client'
import type { Claim, EventDetail, LadderRow, TopicSummary } from '../api/types'
import Chart, { type ChartOption } from '../components/charts/Chart'
import { basemapAvailable } from '../components/map/basemap'
import EventDetailCard from '../components/map/EventDetailCard'
import OperationalMap from '../components/map/OperationalMap'
import Panel from '../components/news/Panel'
import DroneSupply from '../components/priority/DroneSupply'
import { plural } from '../lib/format'
import { toQuery } from '../lib/query'
import {
  categoryLabel,
  PERIODS,
  periodStart,
  type ElectricityLayer,
  type EventTopic,
  type Topic,
} from '../lib/priority'

const INPUT =
  'border-ink-700 bg-ink-800 text-ink-100 rounded border px-2 py-1 text-xs focus:border-sky-500 focus:outline-none'

const TOPICS: Record<Topic, { path: string; title: string; blurb: string; series: string }> = {
  uxs: {
    path: 'uxs',
    title: 'Unmanned systems',
    blurb:
      'Criminal use, seizure, procurement, assembly, training and prosecution involving drones and other unmanned systems (IR 8).',
    series: 'activity',
  },
  energy_theft: {
    path: 'electricity',
    title: 'Electricity theft',
    blurb:
      'Criminal interaction with the electrical grid, with theft as one kind (IR 9; ADR 0014). Reported records, indicators and assessments are kept apart and never added together. Sites are never inferred.',
    series: 'kind',
  },
}

const LAYERS: { key: ElectricityLayer; label: string }[] = [
  { key: 'reported', label: 'Reported' },
  { key: 'indicators', label: 'Indicators' },
  { key: 'assessments', label: 'Assessments' },
]

/** What one view of the page shows: a summary, the events behind it, and its panels. */
interface View {
  eventTopic: EventTopic
  summary?: TopicSummary
  error?: string
  series: string
  /** First tile's label and the empty-state noun. */
  noun: string
  side: { title: string; aside: string; key: string } | 'ladder'
  panels: [string, string][]
}

const VISIBILITY = { aoi: true, poe: false, events: true, crime: false, acledStates: false }

export default function PriorityPage() {
  const { topic: slug } = useParams()
  const topic: Topic = slug === 'electricity' ? 'energy_theft' : 'uxs'
  const meta = TOPICS[topic]
  const [search, setSearch] = useSearchParams()
  const layerParam = search.get('layer')
  const layer: ElectricityLayer = LAYERS.some((l) => l.key === layerParam)
    ? (layerParam as ElectricityLayer)
    : 'reported'
  const [periodKey, setPeriodKey] = useState('1y')
  const period = PERIODS.find((p) => p.key === periodKey) ?? PERIODS[1]
  const params = useMemo(() => ({ start: periodStart(period) }), [period])

  const uxs = usePriorityUxs(params)
  const electricity = usePriorityElectricity(params)

  let view: View | null
  if (topic === 'uxs') {
    view = {
      eventTopic: 'uxs',
      summary: uxs.data,
      error: uxs.error?.message,
      series: 'activity',
      noun: 'unmanned systems events',
      side: 'ladder',
      panels: [
        ['Platform', 'platform'],
        ['Mission', 'mission'],
        ['Payload', 'payload'],
        ['Capability (rungs 6-8)', 'capability'],
        ['Carrier evidence (PIRs 3-5)', 'carrier'],
      ],
    }
  } else if (layer === 'reported') {
    view = {
      eventTopic: 'grid',
      summary: electricity.data?.reported,
      error: electricity.error?.message,
      series: 'kind',
      noun: 'reported grid interactions',
      side: { title: 'Kind of interaction', aside: 'As reported', key: 'kind' },
      panels: [
        ['Theft method', 'method'],
        ['What the power fed', 'powered'],
        ['Facilitator (role)', 'facilitator'],
      ],
    }
  } else if (layer === 'indicators') {
    view = {
      eventTopic: 'energy_indicator',
      summary: electricity.data?.indicators,
      error: electricity.error?.message,
      series: 'indicator',
      noun: 'events with an indicator',
      side: { title: 'Indicator', aside: 'Indicator, not a theft claim', key: 'indicator' },
      panels: [],
    }
  } else {
    view = null
  }
  const summary = view?.summary

  return (
    <div className="h-full overflow-y-auto px-6 py-4">
      <div className="mx-auto max-w-7xl space-y-4">
        <header className="flex flex-wrap items-end gap-3">
          <div className="mr-auto">
            <nav aria-label="Priority topics" className="mb-1 flex gap-1">
              {(Object.keys(TOPICS) as Topic[]).map((t) => (
                <NavLink
                  key={t}
                  to={`/priority/${TOPICS[t].path}`}
                  className={({ isActive }) =>
                    `rounded px-2 py-0.5 text-xs font-medium ${
                      isActive || (t === 'uxs' && !slug)
                        ? 'bg-sky-500/15 text-sky-300'
                        : 'text-ink-500 hover:text-ink-300'
                    }`
                  }
                >
                  {TOPICS[t].title}
                </NavLink>
              ))}
            </nav>
            <h1 className="text-ink-100 text-lg font-semibold">{meta.title}</h1>
            <p className="text-ink-500 max-w-3xl text-xs">{meta.blurb}</p>
          </div>
          {view && (
            <div className="flex items-center gap-3">
              {topic === 'uxs' && (
                <a
                  href={`${API_BASE}/priority/uxs/export.csv${toQuery(params)}`}
                  download
                  className="text-xs text-sky-300 hover:underline"
                  title="News-derived drone records with citations for the selected period. ACLED events are left out (ACLED terms)."
                >
                  Export CSV
                </a>
              )}
              <select
                aria-label="Period"
                value={periodKey}
                onChange={(e) => setPeriodKey(e.target.value)}
                className={INPUT}
              >
                {PERIODS.map((p) => (
                  <option key={p.key} value={p.key}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>
          )}
        </header>

        {topic === 'energy_theft' && (
          <div role="tablist" aria-label="Layers" className="border-ink-700 flex gap-1 border-b">
            {LAYERS.map((l) => (
              <button
                key={l.key}
                type="button"
                role="tab"
                aria-selected={layer === l.key}
                onClick={() => setSearch(l.key === 'reported' ? {} : { layer: l.key })}
                className={`-mb-px border-b-2 px-3 py-1.5 text-xs font-medium ${
                  layer === l.key
                    ? 'border-sky-400 text-sky-300'
                    : 'text-ink-500 hover:text-ink-300 border-transparent'
                }`}
              >
                {l.label}
              </button>
            ))}
          </div>
        )}

        {topic === 'energy_theft' && layer === 'indicators' && electricity.data && (
          <p className="rounded border border-amber-500/30 bg-amber-500/5 px-4 py-2 text-xs text-amber-200">
            {electricity.data.indicator_note}
          </p>
        )}

        {view ? (
          <TopicView view={view} topic={topic} uxs={uxs.data} start={params.start} />
        ) : (
          <Assessments />
        )}

        {summary && summary.acled_events > 0 && (
          <p className="text-ink-500 text-[11px] leading-relaxed">
            {summary.acled_events.toLocaleString()} of these events come from ACLED (Armed Conflict
            Location &amp; Event Data),{' '}
            <a
              href="https://acleddata.com"
              target="_blank"
              rel="noreferrer noopener"
              className="underline"
            >
              acleddata.com
            </a>
            , classified from ACLED's event notes.
          </p>
        )}
      </div>
    </div>
  )
}

function TopicView({
  view,
  topic,
  uxs,
  start,
}: {
  view: View
  topic: Topic
  uxs?: { ladder: LadderRow[]; ladder_note: string }
  start?: string
}) {
  const { summary, side } = view
  return (
    <>
      {view.error && <p className="text-xs text-rose-300">Data unavailable: {view.error}</p>}
      {summary && <Tiles summary={summary} label={view.noun} />}
      {summary && summary.total === 0 && (
        <p className="text-ink-500 border-ink-700 rounded border border-dashed px-4 py-3 text-xs">
          No {view.noun} in this period.
        </p>
      )}

      <div className="grid gap-4 lg:grid-cols-5">
        <Panel title="Map" className="lg:col-span-3" aside="Reported locations, source precision">
          <TopicMap topic={view.eventTopic} start={start} />
        </Panel>
        {side === 'ladder' ? (
          <Panel title="Escalation ladder" className="lg:col-span-2" aside="Owner framework">
            <Ladder rows={uxs?.ladder ?? []} note={uxs?.ladder_note} />
          </Panel>
        ) : (
          <Panel title={side.title} className="lg:col-span-2" aside={side.aside}>
            <Bars counts={summary?.breakdown[side.key]} />
          </Panel>
        )}
      </div>

      <Panel title="Monthly trend" aside={summary?.caveat}>
        <Trend summary={summary} series={view.series} />
      </Panel>

      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        {view.panels.map(([title, key]) => (
          <Panel
            key={key}
            title={title}
            aside={topic === 'energy_theft' ? 'Theft cases' : undefined}
          >
            <Bars counts={summary?.breakdown[key]} />
          </Panel>
        ))}
        <Panel title="States">
          <Bars counts={summary?.states} raw />
        </Panel>
      </div>

      <Panel title="Recent events" aside="Newest first; open a source document for the text">
        <RecentEvents topic={view.eventTopic} start={start} />
      </Panel>

      {topic === 'uxs' && (
        <Panel
          title="Claims about how capability spreads"
          aside="As reported, not findings (ADR 0016); all dates"
        >
          <Claims />
        </Panel>
      )}

      {topic === 'uxs' && <DroneSupply />}
    </>
  )
}

function Assessments() {
  return (
    <Panel title="Municipal assessments" aside="Analysis, not reporting">
      <div className="text-ink-300 max-w-3xl space-y-2 text-xs leading-relaxed">
        <p>
          <span className="text-ink-100 font-medium">Not built yet</span> (ADR 0014 layer 3).
        </p>
        <p>
          When built, an assessment is an analytic judgment, written in estimative language, about a
          municipality with at least two reported grid interactions or indicators from at least two
          independent sources within 12 months. It cites every record it rests on and is shown with
          its confidence and the date it was made, never as a sourced finding. The unit is the
          municipality: an assessment never names, locates or ranks a property, address or account.
          The owner can dismiss one.
        </p>
      </div>
    </Panel>
  )
}

function Tiles({ summary, label }: { summary: TopicSummary; label: string }) {
  const months = summary.months
  const latest = months.at(-1)
  const tiles = [
    [label, summary.total.toLocaleString()],
    ['Independent sources', summary.sources.toLocaleString()],
    ['States', Object.keys(summary.states).length.toLocaleString()],
    ['Latest month', latest ? latest.month : '—'],
  ]
  return (
    <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">
      {tiles.map(([label, value]) => (
        <div key={label} className="border-ink-700 bg-ink-900 rounded-md border px-4 py-3">
          <dt className="text-ink-500 text-[11px] tracking-wide uppercase">{label}</dt>
          <dd className="text-ink-100 mt-1 text-xl font-semibold tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

function TopicMap({ topic, start }: { topic: EventTopic; start?: string }) {
  const aoi = useAoi(2)
  const [basemap, setBasemap] = useState<boolean | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const points = useEventPoints({ topic: [topic], start })
  useEffect(() => {
    let live = true
    basemapAvailable().then((ok) => live && setBasemap(ok))
    return () => {
      live = false
    }
  }, [])
  return (
    <div className="relative h-[360px] overflow-hidden rounded">
      {basemap !== null && (
        <OperationalMap
          aoi={aoi.data}
          events={points.data}
          eventMode="points"
          basemap={basemap}
          visibility={VISIBILITY}
          onEventClick={setSelected}
        />
      )}
      {selected !== null && <EventDetailCard id={selected} onClose={() => setSelected(null)} />}
    </div>
  )
}

function Ladder({ rows, note }: { rows: LadderRow[]; note?: string }) {
  const max = Math.max(1, ...rows.map((r) => r.use + r.capability))
  return (
    <div className="space-y-2 text-xs">
      <ol className="space-y-1.5">
        {[...rows].reverse().map((r) => (
          <li key={r.rung} className="grid grid-cols-[2.5rem_1fr_auto] items-center gap-2">
            <span className="text-ink-500 font-mono tabular-nums">
              {r.rung === 1 ? '1–2' : r.rung}
            </span>
            <div>
              <div className={r.captured ? 'text-ink-100' : 'text-ink-500 italic'}>{r.label}</div>
              {r.captured ? (
                <div className="bg-ink-800 mt-0.5 flex h-1.5 overflow-hidden rounded">
                  <div className="bg-rose-400" style={{ width: `${(r.use / max) * 100}%` }} />
                  <div
                    className="bg-amber-400/70"
                    style={{ width: `${(r.capability / max) * 100}%` }}
                  />
                </div>
              ) : (
                <div className="text-ink-500 text-[11px]">not captured yet</div>
              )}
            </div>
            <span className="text-ink-300 text-right tabular-nums">
              {r.captured ? (
                <>
                  {r.use} <span className="text-ink-500">use</span> · {r.capability}{' '}
                  <span className="text-ink-500">cap.</span>
                  {r.last_seen && (
                    <div className="text-ink-500 text-[11px]">last {r.last_seen}</div>
                  )}
                </>
              ) : (
                '—'
              )}
            </span>
          </li>
        ))}
      </ol>
      <p className="text-ink-500 flex gap-3 text-[11px]">
        <span>
          <span className="mr-1 inline-block h-2 w-2 rounded-sm bg-rose-400" />
          reported use
        </span>
        <span>
          <span className="mr-1 inline-block h-2 w-2 rounded-sm bg-amber-400/70" />
          capability (seizure, procurement, assembly, training, prosecution)
        </span>
      </p>
      {note && <p className="text-ink-500 text-[11px] leading-relaxed">{note}</p>}
    </div>
  )
}

function Trend({ summary, series }: { summary?: TopicSummary; series: string }) {
  const option: ChartOption = useMemo(() => {
    const months = summary?.months ?? []
    const keys = Object.keys(summary?.breakdown[series] ?? {})
    return {
      grid: { left: 36, right: 12, top: 28, bottom: 24 },
      tooltip: { trigger: 'axis' },
      legend: { top: 0, data: keys.map(categoryLabel) },
      xAxis: { type: 'category', data: months.map((m) => m.month) },
      yAxis: { type: 'value', minInterval: 1 },
      series: keys.map((k) => ({
        name: categoryLabel(k),
        type: 'bar',
        stack: 'total',
        data: months.map((m) => m.counts[k] ?? 0),
      })),
    }
  }, [summary, series])
  return <Chart option={option} height={240} label="Monthly count of reported events" />
}

function Bars({ counts, raw = false }: { counts?: Record<string, number>; raw?: boolean }) {
  const entries = Object.entries(counts ?? {})
  if (!entries.length) return <p className="text-ink-500 text-xs">None reported.</p>
  const max = Math.max(...entries.map(([, n]) => n))
  return (
    <ul className="space-y-1.5 text-xs">
      {entries.map(([k, n]) => (
        <li key={k}>
          <div className="flex justify-between gap-2">
            <span className="text-ink-300 truncate">{raw ? k : categoryLabel(k)}</span>
            <span className="text-ink-100 tabular-nums">{n}</span>
          </div>
          <div className="bg-ink-800 mt-0.5 h-1 rounded">
            <div className="h-1 rounded bg-sky-400/80" style={{ width: `${(n / max) * 100}%` }} />
          </div>
        </li>
      ))}
    </ul>
  )
}

function details(e: EventDetail): string[] {
  if (e.uxs_activity) {
    return [
      categoryLabel(e.uxs_activity),
      categoryLabel(e.uxs_platform ?? 'unknown'),
      ...(e.uxs_missions ?? []).map(categoryLabel),
      ...(e.uxs_payloads ?? []).filter((p) => p !== 'none_reported').map(categoryLabel),
      ...(e.uxs_capabilities ?? []).map(categoryLabel),
      ...(e.uxs_carriers ?? []).map(categoryLabel),
    ]
  }
  return [
    ...(e.grid_interaction ? [categoryLabel(e.grid_interaction)] : []),
    ...(e.energy_method
      ? [
          categoryLabel(e.energy_method),
          ...(e.energy_powered ?? []).map(categoryLabel),
          ...(e.energy_facilitator && e.energy_facilitator !== 'none_reported'
            ? [categoryLabel(e.energy_facilitator)]
            : []),
          ...(e.energy_scale ? [e.energy_scale] : []),
        ]
      : []),
    // ADR 0014: indicators suggest theft without claiming it, and say so.
    ...(e.energy_indicators ?? []).map((i) => `Indicator: ${categoryLabel(i)}`),
  ]
}

function Claims() {
  const [mechanism, setMechanism] = useState('')
  const [hideDisputed, setHideDisputed] = useState(false)
  const { data, isPending, error } = useClaims({
    mechanism: mechanism || undefined,
    include_disputed: !hideDisputed,
  })
  const { dispute, remove } = useClaimActions()
  if (error) return <p className="text-xs text-rose-300">Claims unavailable: {error.message}</p>
  if (isPending) return <p className="text-ink-500 text-xs">Loading…</p>
  const items = data?.items ?? []
  return (
    <div className="space-y-2">
      <p className="text-ink-500 text-[11px]">{data?.caveat}</p>
      <div className="flex flex-wrap items-center gap-3">
        <select
          aria-label="Mechanism"
          value={mechanism}
          onChange={(e) => setMechanism(e.target.value)}
          className={INPUT}
        >
          <option value="">All mechanisms ({data?.total ?? 0})</option>
          {Object.entries(data?.mechanisms ?? {}).map(([m, n]) => (
            <option key={m} value={m}>
              {categoryLabel(m)} ({n})
            </option>
          ))}
        </select>
        <label className="text-ink-300 flex items-center gap-1 text-xs">
          <input
            type="checkbox"
            checked={hideDisputed}
            onChange={(e) => setHideDisputed(e.target.checked)}
          />
          Hide disputed
        </label>
      </div>
      {items.length === 0 ? (
        <p className="text-ink-500 text-xs">
          No claims yet. They come from news extraction (extract-v14) and are usually rare.
        </p>
      ) : (
        <ul className="divide-ink-800 divide-y">
          {items.map((c) => (
            <ClaimRow
              key={c.id}
              claim={c}
              busy={dispute.isPending || remove.isPending}
              onDispute={(disputed) => dispute.mutate({ id: c.id, disputed })}
              onDelete={() => {
                if (window.confirm('Delete this claim? Re-extraction will not bring it back.'))
                  remove.mutate(c.id)
              }}
            />
          ))}
        </ul>
      )}
    </div>
  )
}

function ClaimRow({
  claim: c,
  busy,
  onDispute,
  onDelete,
}: {
  claim: Claim
  busy: boolean
  onDispute: (disputed: boolean) => void
  onDelete: () => void
}) {
  const disputed = c.status === 'disputed'
  return (
    <li className={`space-y-1 py-2 text-xs ${disputed ? 'opacity-60' : ''}`}>
      <div className="flex flex-wrap items-center gap-1">
        <span className="rounded bg-sky-500/15 px-1.5 py-0.5 text-sky-300">
          {categoryLabel(c.mechanism)}
        </span>
        <span className="bg-ink-800 text-ink-300 rounded px-1.5 py-0.5">
          {categoryLabel(c.claim_type)}
        </span>
        {c.organization && (
          <span className="bg-ink-800 text-ink-300 rounded px-1.5 py-0.5">{c.organization}</span>
        )}
        {disputed && (
          <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-amber-300">Disputed</span>
        )}
        <span className="text-ink-500 ml-auto tabular-nums">{c.reported_on}</span>
      </div>
      <p className="text-ink-100">{c.summary}</p>
      <p className="text-ink-500">
        Claimant: {c.claimant}
        {c.cited_origin ? ` · cites ${c.cited_origin}` : ''} · {c.source} ({c.reliability}
        {c.credibility}) ·{' '}
        <Link to={`/news/${c.document_id}`} className="text-sky-400 hover:underline">
          doc {c.document_id}
        </Link>
      </p>
      {c.evidence && <p className="text-ink-500 italic">“{c.evidence}”</p>}
      <div className="flex gap-2">
        <button
          type="button"
          disabled={busy}
          onClick={() => onDispute(!disputed)}
          className="text-ink-300 hover:text-ink-100 underline disabled:opacity-50"
        >
          {disputed ? 'Clear dispute' : 'Dispute'}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={onDelete}
          className="text-rose-300 underline hover:text-rose-200 disabled:opacity-50"
        >
          Delete
        </button>
      </div>
    </li>
  )
}

function RecentEvents({ topic, start }: { topic: EventTopic; start?: string }) {
  const { data, isPending } = useEventList({ topic: [topic], start, limit: 25 })
  if (isPending) return <p className="text-ink-500 text-xs">Loading…</p>
  const items = data?.items ?? []
  if (!items.length) return <p className="text-ink-500 text-xs">No events in this period.</p>
  return (
    <table className="w-full text-left text-xs">
      <thead className="text-ink-500">
        <tr>
          <th className="py-1 pr-3 font-medium">Date</th>
          <th className="py-1 pr-3 font-medium">Place</th>
          <th className="py-1 pr-3 font-medium">Reported detail</th>
          <th className="py-1 pr-3 font-medium">Summary</th>
          <th className="py-1 font-medium">Source</th>
        </tr>
      </thead>
      <tbody className="divide-ink-800 divide-y">
        {items.map((e) => (
          <tr key={e.id} className="align-top">
            <td className="text-ink-300 py-1.5 pr-3 whitespace-nowrap tabular-nums">
              {e.event_date}
            </td>
            <td className="text-ink-300 py-1.5 pr-3">
              {[e.location_name, e.admin2_name, e.admin1_name].filter(Boolean).join(', ') || '—'}
            </td>
            <td className="py-1.5 pr-3">
              <div className="flex flex-wrap gap-1">
                {details(e).map((d) => (
                  <span key={d} className="bg-ink-800 text-ink-300 rounded px-1.5 py-0.5">
                    {d}
                  </span>
                ))}
              </div>
            </td>
            <td className="text-ink-300 py-1.5 pr-3">{e.description ?? '—'}</td>
            <td className="py-1.5 whitespace-nowrap">
              {e.document_ids.length ? (
                e.document_ids.map((id) => (
                  <Link key={id} to={`/news/${id}`} className="mr-2 text-sky-400 hover:underline">
                    doc {id}
                  </Link>
                ))
              ) : (
                <span className="text-ink-500">{e.source}</span>
              )}
              <div className="text-ink-500">{plural(e.actors.length, 'actor')}</div>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
