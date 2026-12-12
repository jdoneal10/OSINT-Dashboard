import { useState } from 'react'
import { useDesignationGroups, useDesignations } from '../api/hooks'
import type { LinkedParty } from '../api/types'
import Panel from '../components/news/Panel'

const TYPES = [
  { value: '', label: 'All types' },
  { value: 'fto', label: 'FTO (State, INA 219)' },
  { value: 'sdgt', label: 'SDGT (EO 13224)' },
  { value: 'sdn', label: 'OFAC SDN listing' },
]
const PROGRAMS = ['', 'SDNTK', 'ILLICIT-DRUGS-EO14059', 'TCO', 'SDGT', 'FTO']
const PAGE = 50

const INPUT =
  'border-ink-700 bg-ink-800 text-ink-100 rounded border px-2 py-1 text-xs focus:border-sky-500 focus:outline-none'

const BASIS = {
  named: 'named in the action',
  linked: 'linked by OFAC',
  linked_via: 'through a linked party',
}

function partyLabel(p: LinkedParty) {
  if (p.name) return p.name
  if (p.us_person) return 'a U.S. person (name withheld)'
  return p.type === 'individual' ? 'a listed individual' : 'a party not found on the list'
}

/** OFAC's links, one indent per step, each with its own OFAC record. */
function Links({ parties, step = 1 }: { parties: LinkedParty[]; step?: number }) {
  return (
    <ul className={step > 1 ? 'border-ink-700 ml-1 border-l pl-2' : 'mt-1'}>
      {parties.map((p, i) => (
        <li key={`${p.name ?? p.type}-${i}`} className="text-ink-500">
          {step > 1 ? 'in turn linked to ' : 'Linked to '}
          {p.source_url ? (
            <a
              href={p.source_url}
              target="_blank"
              rel="noreferrer noopener"
              className="text-ink-300 hover:underline"
            >
              {partyLabel(p)}
            </a>
          ) : (
            <span className="text-ink-300">{partyLabel(p)}</span>
          )}
          {p.linked_to.length > 0 && <Links parties={p.linked_to} step={step + 1} />}
        </li>
      ))}
    </ul>
  )
}

export default function DesignationsPage() {
  const [type, setType] = useState('')
  const [program, setProgram] = useState('')
  const [individuals, setIndividuals] = useState(false)
  const [group, setGroup] = useState('')
  const [offset, setOffset] = useState(0)
  const { data: groups } = useDesignationGroups({
    include_individual_listings: individuals || undefined,
  })
  const { data, isPending, error, isFetching } = useDesignations({
    type: type || undefined,
    program: program || undefined,
    actor: group || undefined,
    include_individual_listings: individuals || undefined,
    limit: PAGE,
    offset,
  })
  const reset =
    <T,>(fn: (v: T) => void) =>
    (v: T) => {
      fn(v)
      setOffset(0)
    }

  return (
    <div className="h-full overflow-y-auto px-6 py-4">
      <div className="mx-auto max-w-6xl space-y-4">
        <header className="flex flex-wrap items-end gap-3">
          <div className="mr-auto">
            <h1 className="text-ink-100 text-lg font-semibold">Designations and sanctions</h1>
            <p className="text-ink-500 text-xs">
              Public U.S. legal actions with a Mexico or Central America nexus: FTO and SDGT
              designations (Federal Register) and OFAC SDN listings.
            </p>
          </div>
          <select
            aria-label="Type"
            value={type}
            onChange={(e) => reset(setType)(e.target.value)}
            className={INPUT}
          >
            {TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
          <select
            aria-label="Program"
            value={program}
            onChange={(e) => reset(setProgram)(e.target.value)}
            className={INPUT}
          >
            {PROGRAMS.map((p) => (
              <option key={p} value={p}>
                {p || 'All programs'}
              </option>
            ))}
          </select>
          <select
            aria-label="Group"
            value={group}
            onChange={(e) => reset(setGroup)(e.target.value)}
            className={INPUT}
          >
            <option value="">All groups</option>
            {groups?.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name} ({g.named + g.linked + g.linked_via})
              </option>
            ))}
          </select>
          <label className="text-ink-300 flex items-center gap-2 text-xs">
            <input
              type="checkbox"
              className="accent-sky-500"
              checked={individuals}
              onChange={(e) => reset(setIndividuals)(e.target.checked)}
            />
            Include individual listings
          </label>
        </header>
        {individuals && (
          <p className="rounded border border-amber-500/40 bg-amber-950/30 px-3 py-2 text-xs text-amber-200">
            Individuals appear only as named in the public OFAC record, with the parties OFAC links
            them to. A link is OFAC&apos;s statement, not proof of membership. U.S. persons&apos;
            listings carry no links.
          </p>
        )}
        {error && <p className="text-sm text-rose-300">{error.message}</p>}
        <Panel
          title="Actions"
          aside={
            data
              ? `${data.total.toLocaleString()} records${isFetching ? ' · loading…' : ''}`
              : undefined
          }
        >
          {isPending ? (
            <p className="text-ink-500 text-xs">Loading…</p>
          ) : (
            <table className="w-full text-xs">
              <thead>
                <tr className="text-ink-500 text-left text-[10px] tracking-wider uppercase">
                  <th className="py-1.5 pr-3">Date</th>
                  <th className="pr-3">Type</th>
                  <th className="pr-3">Program</th>
                  <th className="pr-3">Listed party</th>
                  <th className="pr-3">Known groups</th>
                  <th>Record</th>
                </tr>
              </thead>
              <tbody>
                {data?.items.map((d) => (
                  <tr key={d.id} className="border-ink-700 border-t align-top">
                    <td className="py-2 pr-3 whitespace-nowrap tabular-nums">
                      {d.designation_type === 'sdn' ? (
                        <span title="The SDN file carries no listing date: first seen in our pulls of the list">
                          ≤ {d.action_date}
                        </span>
                      ) : (
                        d.action_date
                      )}
                    </td>
                    <td className="pr-3 uppercase">{d.designation_type}</td>
                    <td className="text-ink-300 pr-3">{d.program?.replaceAll(';', ', ') ?? '—'}</td>
                    <td className="pr-3">
                      {d.listed_parties.map((p) => (
                        <div key={p.name}>
                          {p.name}
                          <span className="text-ink-500"> · {p.type}</span>
                        </div>
                      ))}
                      {d.designation_type !== 'sdn' && (
                        <div className="text-ink-500 mt-0.5">{d.title}</div>
                      )}
                      {d.linked_to.length > 0 && <Links parties={d.linked_to} />}
                    </td>
                    <td className="text-ink-300 pr-3">
                      {d.actors.length === 0 && '—'}
                      {d.actors.map((a) => (
                        <div key={a.id}>
                          {a.name}
                          <span className="text-ink-500"> · {BASIS[a.basis]}</span>
                        </div>
                      ))}
                    </td>
                    <td>
                      {d.source_url ? (
                        <a
                          href={d.source_url}
                          target="_blank"
                          rel="noreferrer noopener"
                          className="text-sky-400 hover:underline"
                        >
                          {d.source.toUpperCase()} ↗
                        </a>
                      ) : (
                        d.source.toUpperCase()
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {data && data.total > PAGE && (
            <div className="text-ink-500 mt-3 flex items-center justify-between text-xs">
              <button
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE))}
                className="hover:text-ink-100 disabled:opacity-40"
              >
                ← Newer
              </button>
              <span>
                {offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total.toLocaleString()}
              </span>
              <button
                disabled={offset + PAGE >= data.total}
                onClick={() => setOffset(offset + PAGE)}
                className="hover:text-ink-100 disabled:opacity-40"
              >
                Older →
              </button>
            </div>
          )}
        </Panel>
        <p className="text-ink-500 text-[11px]">
          Sources: U.S. Treasury OFAC SDN list; Federal Register (Department of State notices). U.S.
          government works.
        </p>
        <p className="text-ink-500 text-[11px]">
          Links are OFAC&apos;s own (&quot;Linked To&quot;). They mean OFAC listed the party for a
          tie to the other, such as ownership, control, support or acting on its behalf; OFAC does
          not say which, and they do not show membership. A group reached through a linked party is
          one step weaker than a direct link. A listing with no known group may still have one OFAC
          does not state.
        </p>
      </div>
    </div>
  )
}
