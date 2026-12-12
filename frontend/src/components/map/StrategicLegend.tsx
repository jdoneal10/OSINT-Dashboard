import type { StrategicSiteCollection } from '../../api/types'
import { NATION_COLORS } from '../../lib/strategic'

interface Props {
  data?: StrategicSiteCollection
  loading: boolean
  error: string | null
}

/** Legend and caveat for the state-linked sites layer (ADR 0011). */
export default function StrategicLegend({ data, loading, error }: Props) {
  const counts: Record<string, number> = {}
  for (const f of data?.features ?? []) {
    counts[f.properties.actor_nation] = (counts[f.properties.actor_nation] ?? 0) + 1
  }
  return (
    <div className="text-ink-400 space-y-1.5 pb-1 pl-6 text-xs">
      <div className="flex flex-wrap gap-3">
        {Object.entries(NATION_COLORS).map(([nation, color]) => (
          <span key={nation}>
            <span style={{ color }}>●</span> {nation}
            {data && <span className="text-ink-500 tabular-nums"> {counts[nation] ?? 0}</span>}
          </span>
        ))}
      </div>
      {loading && <p>Loading…</p>}
      {error && <p className="text-rose-300">Unavailable: {error}</p>}
      <p className="text-ink-500 leading-relaxed">
        Chinese, Russian and Iranian state-linked sites in Mexico: port operators, drone retail,
        offices. Context, not TCO activity. {data?.attribution}
      </p>
    </div>
  )
}
