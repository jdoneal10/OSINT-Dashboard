import type { InfrastructureCategory } from '../../api/types'
import {
  INFRA_COLORS,
  INFRA_DENSE_ZOOM,
  INFRA_OTHER_COLOR,
  infraLabel,
} from '../../lib/infrastructure'

interface Props {
  categories: InfrastructureCategory[]
  selected: string[]
  onChange: (next: string[]) => void
  zoom: number | null
  shown: number | null
  truncated: boolean
  loading: boolean
  error: string | null
}

/** Category filter and caveats for the infrastructure layer (ADR 0018). */
export default function InfrastructureControls(props: Props) {
  const { categories, selected, onChange, zoom } = props
  const toggle = (c: string) =>
    onChange(selected.includes(c) ? selected.filter((x) => x !== c) : [...selected, c])
  const dense = zoom !== null && zoom >= INFRA_DENSE_ZOOM
  return (
    <div className="space-y-2 pb-2 pl-6 text-xs" aria-label="Infrastructure categories">
      <ul className="space-y-0.5">
        {categories.map((c) => (
          <li key={c.category}>
            <label className="flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={selected.includes(c.category)}
                onChange={() => toggle(c.category)}
                className="accent-sky-500"
              />
              <span
                className="h-2 w-2 rounded-full"
                style={{ background: INFRA_COLORS[c.category] ?? INFRA_OTHER_COLOR }}
              />
              <span className="text-ink-300 flex-1">{infraLabel(c.category)}</span>
              <span className="text-ink-500 tabular-nums">{c.sites.toLocaleString()}</span>
            </label>
          </li>
        ))}
      </ul>
      <p className="text-ink-500" role="status">
        {props.error
          ? `Unavailable: ${props.error}`
          : props.loading && props.shown === null
            ? 'Loading sites…'
            : `${(props.shown ?? 0).toLocaleString()} sites in view${props.truncated ? ' (limit reached; zoom in)' : ''}. ${
                dense
                  ? 'All sites shown.'
                  : `Major sites only; zoom in past ${INFRA_DENSE_ZOOM} for every site.`
              }`}
      </p>
      <p className="text-ink-500 leading-relaxed">
        As mapped in OpenStreetMap and NGA GeoNames, compiled by PiX; positions and types are not
        verified. Security-force positions are never stored (rule 4).
      </p>
    </div>
  )
}
