import { useStrategicDroneSupply } from '../../api/hooks'
import { NATION_COLORS, NATION_OTHER_COLOR } from '../../lib/strategic'
import Panel from '../news/Panel'

/** Commercial drone supply in Mexico by state, beside the drone events on record there
 * (ADR 0011, ADR 0009): the market cartels adapt from, as context, never as diversion. */
export default function DroneSupply() {
  const q = useStrategicDroneSupply()
  const data = q.data
  const total = data?.states.reduce((n, s) => n + s.sites.length, 0) ?? 0
  return (
    <Panel
      title="Commercial drone supply (context)"
      aside={data ? `${total} state-linked sites · ${data.states.length} states` : undefined}
    >
      {q.isPending && <p className="text-ink-500 text-xs">Loading…</p>}
      {q.error && (
        <p className="text-ink-500 text-xs">
          No state-linked sites are loaded. Import the owner&apos;s PiX export with make ingest
          SOURCE=strategic FILE=….
        </p>
      )}
      {data && data.states.length > 0 && (
        <>
          <table className="w-full text-xs">
            <thead className="text-ink-500 text-left">
              <tr>
                <th className="py-1 font-medium">State</th>
                <th className="font-medium">Retail, distribution and training sites</th>
                <th className="text-right font-medium">Drone events on record</th>
              </tr>
            </thead>
            <tbody className="text-ink-300">
              {data.states.map((s) => (
                <tr key={s.admin1_code} className="border-ink-800 border-t align-top">
                  <td className="text-ink-100 py-1 pr-2">{s.state}</td>
                  <td className="pr-2">
                    {s.sites.map((site, i) => (
                      <span key={site.id}>
                        {i > 0 && '; '}
                        <span
                          style={{ color: NATION_COLORS[site.actor_nation] ?? NATION_OTHER_COLOR }}
                        >
                          ●
                        </span>{' '}
                        {site.source_url ? (
                          <a
                            href={site.source_url}
                            target="_blank"
                            rel="noreferrer"
                            title={`${site.actor_name} · ${site.n_sources} cited source(s)`}
                            className="hover:underline"
                          >
                            {site.name}
                          </a>
                        ) : (
                          site.name
                        )}
                      </span>
                    ))}
                  </td>
                  <td className="text-right tabular-nums">{s.drone_events}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.unplaced > 0 && (
            <p className="text-ink-500 mt-2 text-[11px]">
              {data.unplaced} more site(s) have no point inside a Mexican state.
            </p>
          )}
          <p className="text-ink-400 mt-3 text-[11px]">{data.events_note}</p>
          <p className="text-ink-400 mt-1 text-[11px]">{data.notice}</p>
          <p className="text-ink-500 mt-1 text-[11px]">{data.attribution}</p>
        </>
      )}
    </Panel>
  )
}
