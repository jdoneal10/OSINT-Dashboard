import { useStrategicCorridorNodes } from '../../api/hooks'
import { NATION_COLORS, NATION_OTHER_COLOR } from '../../lib/strategic'
import Panel from '../news/Panel'

const TYPE_LABEL: Record<string, string> = {
  seaport: 'Seaport',
  airport: 'Airport',
  poe: 'Border crossing',
}

/** Who runs the logistics at each corridor node: state-linked terminal operators, shipping
 * lines and logistics firms near Mexican ports, airports and crossings (ADR 0011). Context for
 * IR 5, never TCO activity. */
export default function StrategicNodes() {
  const q = useStrategicCorridorNodes()
  const data = q.data
  return (
    <Panel
      title="State-linked operators at corridor nodes (context)"
      aside={data ? `within ${data.radius_km} km · ${data.nodes.length} nodes` : undefined}
    >
      {q.isPending && <p className="text-ink-500 text-xs">Loading…</p>}
      {q.error && (
        <p className="text-ink-500 text-xs">
          No state-linked sites are loaded. Import the owner&apos;s PiX export with make ingest
          SOURCE=strategic FILE=….
        </p>
      )}
      {data && data.nodes.length === 0 && (
        <p className="text-ink-500 text-xs">
          No state-linked logistics sites near a corridor node.
        </p>
      )}
      {data && data.nodes.length > 0 && (
        <>
          <table className="w-full text-xs">
            <thead className="text-ink-500 text-left">
              <tr>
                <th className="py-1 font-medium">Node</th>
                <th className="font-medium">Site</th>
                <th className="font-medium">Operator or owner</th>
                <th className="text-right font-medium">Distance</th>
                <th className="pl-3 text-right font-medium">Sources</th>
              </tr>
            </thead>
            <tbody className="text-ink-300">
              {data.nodes.flatMap((node) =>
                node.sites.map((site, i) => (
                  <tr key={`${node.slug}-${site.id}`} className="border-ink-800 border-t align-top">
                    <td className="text-ink-100 py-1 pr-2">
                      {i === 0 && (
                        <>
                          {node.name}
                          <div className="text-ink-500">
                            {TYPE_LABEL[node.node_type] ?? node.node_type}
                          </div>
                        </>
                      )}
                    </td>
                    <td className="pr-2">
                      {site.name}
                      {site.subcategory && <div className="text-ink-500">{site.subcategory}</div>}
                    </td>
                    <td className="pr-2">
                      <span
                        style={{ color: NATION_COLORS[site.actor_nation] ?? NATION_OTHER_COLOR }}
                      >
                        ●
                      </span>{' '}
                      {site.actor_name}
                      <span className="text-ink-500"> ({site.actor_nation})</span>
                    </td>
                    <td className="text-right tabular-nums">{site.distance_km} km</td>
                    <td className="pl-3 text-right">
                      {site.source_url ? (
                        <a
                          href={site.source_url}
                          target="_blank"
                          rel="noreferrer"
                          title={site.source_title ?? undefined}
                          className="text-sky-400 hover:underline"
                        >
                          {site.n_sources}
                        </a>
                      ) : (
                        site.n_sources
                      )}
                    </td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
          <p className="text-ink-400 mt-3 text-[11px]">{data.notice}</p>
          <p className="text-ink-500 mt-1 text-[11px]">{data.attribution}</p>
        </>
      )}
    </Panel>
  )
}
