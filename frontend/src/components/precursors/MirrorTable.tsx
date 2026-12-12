import type { MirrorGap } from '../../api/types'
import { compact } from '../../lib/trade'

const MIN_SHOWN = 10_000 // USD: smaller partner-years are samples and noise

/**
 * Mexico-reported imports from each mirror partner against the partner's reported exports to
 * Mexico, by year (USD; years both sides filed in full). Flagged rows: Mexico records under
 * half of a partner-reported total of at least $100K.
 */
export default function MirrorTable({ gaps }: { gaps: MirrorGap[] }) {
  if (!gaps.length) {
    return (
      <p className="text-ink-500 text-xs">
        No year in which both Mexico and a mirror partner reported this trade in full.
      </p>
    )
  }
  const rows = gaps
    .filter((g) => Math.max(g.mexico_reported, g.partner_reported) >= MIN_SHOWN)
    .sort((a, b) => b.year - a.year || a.partner.localeCompare(b.partner))
  const hidden = gaps.length - rows.length
  return (
    <div className="max-h-72 overflow-y-auto">
      <table className="w-full text-xs">
        <thead className="text-ink-500 bg-ink-900 sticky top-0 text-left">
          <tr>
            <th className="py-1 font-medium">Year</th>
            <th className="font-medium">Partner</th>
            <th className="text-right font-medium">Mexico reports importing</th>
            <th className="text-right font-medium">Partner reports exporting</th>
            <th className="text-right font-medium">Ratio</th>
          </tr>
        </thead>
        <tbody className="text-ink-300">
          {rows.map((g) => (
            <tr
              key={`${g.year}-${g.partner}`}
              className={`border-ink-800 border-t ${g.flag ? 'bg-amber-500/10 text-amber-200' : ''}`}
            >
              <td className="py-1">{g.year}</td>
              <td>{g.partner}</td>
              <td className="text-right">{compact(g.mexico_reported, 'USD')}</td>
              <td className="text-right">{compact(g.partner_reported, 'USD')}</td>
              <td className="text-right">
                {g.ratio == null ? '—' : g.ratio.toFixed(2)}
                {g.flag && <span className="sr-only"> (gap)</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {hidden > 0 && (
        <p className="text-ink-500 mt-1 text-[11px]">
          {hidden} partner-year{hidden === 1 ? '' : 's'} under $10K on both sides not shown.
        </p>
      )}
    </div>
  )
}
