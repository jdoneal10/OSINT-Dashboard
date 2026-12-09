import type { TradeEvent } from '../../api/types'

/** Cited policy events (data/reference/trade_events.yaml) for the codes on screen. */
export default function EventList({ events }: { events: TradeEvent[] }) {
  if (!events.length) {
    return <p className="text-ink-500 text-xs">No cited policy event concerns these codes.</p>
  }
  return (
    <ul className="space-y-2 text-xs">
      {events.map((e) => (
        <li key={e.slug}>
          <div className="text-ink-100">
            <span className="text-amber-300">{e.date}</span> · {e.country} · {e.title}
          </div>
          <p className="text-ink-400">{e.summary}</p>
          <p className="text-ink-500 text-[11px]">
            Source:{' '}
            {e.sources.map((s, i) => (
              <span key={s.url}>
                {i > 0 && '; '}
                <a
                  href={s.url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-sky-400 hover:underline"
                >
                  {s.publisher}
                </a>
              </span>
            ))}
          </p>
        </li>
      ))}
    </ul>
  )
}
