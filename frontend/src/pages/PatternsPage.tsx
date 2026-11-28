import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { usePatternCandidates } from '../api/hooks'
import type { PatternCandidate, PatternCandidates, PatternKind } from '../api/types'
import EventDetailCard from '../components/map/EventDetailCard'
import Panel from '../components/news/Panel'
import { plural } from '../lib/format'

const INPUT =
  'border-ink-700 bg-ink-800 text-ink-100 rounded border px-2 py-1 text-xs focus:border-sky-500 focus:outline-none'

const TOPICS = [
  { key: '', label: 'IRs 8 and 9' },
  { key: 'uxs', label: 'Unmanned systems' },
  { key: 'energy', label: 'Electricity and grid' },
]

const KIND: Record<PatternKind, { label: string; className: string }> = {
  first: { label: 'First reported', className: 'bg-rose-500/15 text-rose-300' },
  first_in_state: { label: 'First in a state', className: 'bg-amber-500/15 text-amber-300' },
  share_shift: { label: 'Rising share', className: 'bg-sky-500/15 text-sky-300' },
  emerging_term: { label: 'Emerging phrase', className: 'bg-violet-500/15 text-violet-300' },
}

const TOPIC_LABEL = { uxs: 'UxS', energy: 'Electricity' } as const

/**
 * Emerging-pattern candidates (ADR 0015, IR 7): what the local detectors flag for the owner's
 * review. Read-only; a candidate becomes an indicator only when the owner writes it into
 * framework §4.
 */
export default function PatternsPage() {
  const [topic, setTopic] = useState('')
  const [inactive, setInactive] = useState(false)
  const [open, setOpen] = useState<number | null>(null)
  const [event, setEvent] = useState<number | null>(null)
  const params = useMemo(
    () => ({ ...(topic ? { topic: [topic] } : {}), include_inactive: inactive }),
    [topic, inactive],
  )
  const { data, isPending, error } = usePatternCandidates(params)

  return (
    <div className="relative h-full overflow-y-auto px-6 py-4">
      <div className="mx-auto max-w-7xl space-y-4">
        <header className="flex flex-wrap items-end gap-3">
          <div className="mr-auto">
            <h1 className="text-ink-100 text-lg font-semibold">Emerging patterns</h1>
            <p className="text-ink-500 max-w-3xl text-xs">
              Candidate patterns for indications and warning (IR 7; ADR 0015): firsts, rising shares
              and rising phrases in what sources report about unmanned systems and the grid.
              Detected locally each day
              {data?.as_of ? `; latest run as of ${data.as_of}` : ''}.
            </p>
          </div>
          <select
            aria-label="Topic"
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            className={INPUT}
          >
            {TOPICS.map((t) => (
              <option key={t.key} value={t.key}>
                {t.label}
              </option>
            ))}
          </select>
          <label className="text-ink-300 flex items-center gap-1.5 text-xs">
            <input
              type="checkbox"
              checked={inactive}
              onChange={(e) => setInactive(e.target.checked)}
            />
            Include candidates no longer met
          </label>
        </header>

        {data && (
          <div className="space-y-1 rounded border border-amber-500/30 bg-amber-500/5 px-4 py-2 text-xs text-amber-200">
            <p>{data.caveat}</p>
            <p className="text-amber-200/70">{data.thresholds}</p>
          </div>
        )}
        {error && <p className="text-xs text-rose-300">Data unavailable: {error.message}</p>}

        <Panel title="Candidates" aside="By topic and kind, strongest first">
          {isPending ? (
            <p className="text-ink-500 text-xs">Loading…</p>
          ) : !data?.items.length ? (
            <p className="text-ink-500 text-xs">
              No candidates meet the thresholds{data?.as_of ? '' : ' yet; the detector runs daily'}.
            </p>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="text-ink-500">
                <tr>
                  <th className="py-1 pr-3 font-medium">Kind</th>
                  <th className="py-1 pr-3 font-medium">Candidate</th>
                  <th className="py-1 pr-3 font-medium">Topic</th>
                  <th className="py-1 pr-3 font-medium">Evidence</th>
                  <th className="py-1 pr-3 font-medium">Reported</th>
                  <th className="py-1 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-ink-800 divide-y">
                {data.items.map((c) => (
                  <CandidateRow
                    key={c.id}
                    c={c}
                    open={open === c.id}
                    onToggle={() => setOpen(open === c.id ? null : c.id)}
                    onEvent={setEvent}
                  />
                ))}
              </tbody>
            </table>
          )}
        </Panel>

        {data && <Baselines baselines={data.term_baselines} />}

        {data && data.acled_events > 0 && (
          <p className="text-ink-500 text-[11px] leading-relaxed">
            {plural(data.acled_events, 'candidate')} rest partly on ACLED (Armed Conflict Location
            &amp; Event Data),{' '}
            <a
              href="https://acleddata.com"
              target="_blank"
              rel="noreferrer noopener"
              className="underline"
            >
              acleddata.com
            </a>
            , counted through the outlets ACLED cites.
          </p>
        )}
      </div>
      {event !== null && <EventDetailCard id={event} onClose={() => setEvent(null)} />}
    </div>
  )
}

function CandidateRow({
  c,
  open,
  onToggle,
  onEvent,
}: {
  c: PatternCandidate
  open: boolean
  onToggle: () => void
  onEvent: (id: number) => void
}) {
  const ev = c.evidence
  const kind = KIND[c.kind]
  return (
    <>
      <tr className={`align-top ${c.active ? '' : 'opacity-60'}`}>
        <td className="py-1.5 pr-3 whitespace-nowrap">
          <span className={`rounded px-1.5 py-0.5 ${kind.className}`}>{kind.label}</span>
        </td>
        <td className="py-1.5 pr-3">
          <button
            type="button"
            onClick={onToggle}
            aria-expanded={open}
            className="text-ink-100 text-left hover:text-sky-300"
          >
            {c.label}
          </button>
          {c.kind === 'share_shift' && ev.baseline_share !== undefined && (
            <div className="text-ink-500">
              share {pct(ev.baseline_share)} → {pct(ev.recent_share ?? 0)} of the topic&apos;s
              records
            </div>
          )}
        </td>
        <td className="text-ink-300 py-1.5 pr-3">{TOPIC_LABEL[c.topic]}</td>
        <td className="text-ink-300 py-1.5 pr-3 whitespace-nowrap tabular-nums">
          {plural(ev.records, 'record')} · {plural(ev.independent_sources, 'source')} ·{' '}
          {plural(ev.places, 'place')}
        </td>
        <td className="text-ink-300 py-1.5 pr-3 whitespace-nowrap tabular-nums">
          {ev.first_seen === ev.last_seen ? ev.first_seen : `${ev.first_seen} – ${ev.last_seen}`}
        </td>
        <td className="text-ink-500 py-1.5">{c.active ? c.status : 'no longer met'}</td>
      </tr>
      {open && (
        <tr>
          <td />
          <td colSpan={5} className="pb-3">
            <div className="bg-ink-800/60 space-y-2 rounded px-3 py-2">
              <div>
                <span className="text-ink-500">Records: </span>
                {ev.event_ids.map((id) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => onEvent(id)}
                    className="mr-2 text-sky-400 hover:underline"
                  >
                    event {id}
                  </button>
                ))}
              </div>
              {ev.document_ids.length > 0 && (
                <div>
                  <span className="text-ink-500">Documents: </span>
                  {ev.document_ids.map((id) => (
                    <Link key={id} to={`/news/${id}`} className="mr-2 text-sky-400 hover:underline">
                      doc {id}
                    </Link>
                  ))}
                </div>
              )}
              {ev.outlets && ev.outlets.length > 0 && (
                <div className="text-ink-300">
                  <span className="text-ink-500">Outlets: </span>
                  {ev.outlets.join(', ')}
                </div>
              )}
              <div className="text-ink-500">
                First detected {c.first_detected_at.slice(0, 10)}, last{' '}
                {c.last_detected_at.slice(0, 10)}
                {ev.corpus ? `; compared within ${ev.corpus === 'acled' ? 'ACLED' : 'news'}` : ''}.
                To make it an indicator, write it into framework §4.
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  )
}

function Baselines({ baselines }: { baselines: PatternCandidates['term_baselines'] }) {
  const rows = Object.entries(baselines).flatMap(([topic, corpora]) =>
    Object.entries(corpora).map(([corpus, b]) => ({ topic, corpus, ...b })),
  )
  return (
    <Panel title="Phrase baselines" aside="Emerging phrases start once a corpus has its baseline">
      <ul className="grid gap-2 text-xs sm:grid-cols-2 lg:grid-cols-4">
        {rows.map((r) => {
          const ready = r.baseline >= r.needed
          return (
            <li key={`${r.topic}-${r.corpus}`} className="border-ink-700 rounded border px-3 py-2">
              <div className="text-ink-300">
                {TOPIC_LABEL[r.topic as keyof typeof TOPIC_LABEL] ?? r.topic},{' '}
                {r.corpus === 'acled' ? 'ACLED' : 'news'}
              </div>
              <div className={ready ? 'text-emerald-300' : 'text-ink-500'}>
                {ready
                  ? `ready: ${r.baseline} older records`
                  : `building: ${r.baseline} of ${r.needed} older records`}
                {r.recent === 0 ? ' · nothing recent' : ` · ${r.recent} recent`}
              </div>
            </li>
          )
        })}
      </ul>
    </Panel>
  )
}

function pct(x: number): string {
  return `${(x * 100).toFixed(x < 0.1 ? 1 : 0)}%`
}
