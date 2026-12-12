import { Link, useParams } from 'react-router'
import { api } from '../api/client'
import { useRenderAnalysisPage, useSnapshots } from '../api/hooks'

/**
 * An analysis page: a snapshot sheet with no map (watch-item scorecard and CBP charts),
 * rendered by the backend from data/snapshots/<name>.page.json. Render again redraws the
 * charts from current data; the PNG is saved beside the spec.
 */
export default function AnalysisPage() {
  const { name = '' } = useParams()
  const list = useSnapshots()
  const render = useRenderAnalysisPage(name)
  const page = list.data?.find((s) => s.name === name && s.kind === 'analysis')
  const version = render.data ? String(render.data.bytes) + (page?.png_saved_at ?? '') : page?.png_saved_at // prettier-ignore

  return (
    <div className="space-y-4 p-6">
      <div className="flex flex-wrap items-center gap-3">
        <Link to="/snapshots" className="text-sm text-sky-300 hover:underline">
          All snapshots
        </Link>
        <button
          type="button"
          onClick={() => render.mutate()}
          disabled={render.isPending || (list.isSuccess && !page)}
          className="bg-ink-700 text-ink-100 hover:bg-ink-500 rounded px-3 py-1 text-sm disabled:opacity-50"
        >
          {render.isPending ? 'Rendering…' : 'Render again from current data'}
        </button>
        <span className="text-ink-500 text-xs" role="status">
          {render.data
            ? `Saved ${render.data.path} (${Math.round(render.data.bytes / 1024)} KB)`
            : render.isError
              ? `Render failed: ${String(render.error)}`
              : page?.png_saved_at
                ? `PNG saved ${page.png_saved_at.slice(0, 16).replace('T', ' ')}`
                : ''}
        </span>
      </div>

      {list.isSuccess && !page && (
        <p className="text-sm text-rose-400">
          No analysis page named {name} in data/snapshots/ (expected {name}.page.json).
        </p>
      )}
      {page && !page.png_saved_at && !render.data && (
        <p className="text-ink-500 text-sm">Not rendered yet: use Render to draw it.</p>
      )}
      {page && (page.png_saved_at || render.data) && (
        <a href={api.snapshotPngUrl(name, version)} target="_blank" rel="noreferrer">
          <img
            src={api.snapshotPngUrl(name, version)}
            alt={page.title}
            className="border-ink-700 w-full max-w-[1600px] rounded border"
          />
        </a>
      )}
    </div>
  )
}
