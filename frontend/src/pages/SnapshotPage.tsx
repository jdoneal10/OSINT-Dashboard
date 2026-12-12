import type * as maplibregl from 'maplibre-gl'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'
import { api } from '../api/client'
import { useAoi, useSaveSnapshotPng, useSnapshot, useSnapshots } from '../api/hooks'
import type { Snapshot } from '../api/types'
import { basemapAvailable } from '../components/map/basemap'
import SnapshotMap from '../components/map/SnapshotMap'
import { drawSheet, EXPORT_SCALE, MAP_RECT, SHEET, SNAPSHOT_INK, colorOf } from '../lib/snapshot'

export default function SnapshotPage() {
  const { name } = useParams()
  return name ? <SnapshotView name={name} /> : <SnapshotList />
}

function SnapshotList() {
  const list = useSnapshots()
  return (
    <div className="space-y-4 p-6">
      <header>
        <h1 className="text-ink-100 text-lg font-semibold">Snapshots</h1>
        <p className="text-ink-500 text-sm">
          Map snapshots put chosen records on the dashboard map with the owner&apos;s analytic text;
          analysis pages carry the scorecard and charts behind them. Specs live in data/snapshots/
          (kept local, never committed), and each PNG is saved beside its spec.
        </p>
      </header>
      {list.isError && <p className="text-sm text-rose-400">{String(list.error)}</p>}
      {list.data?.length === 0 && (
        <p className="text-ink-500 text-sm">No snapshot specs in data/snapshots/ yet.</p>
      )}
      <ul className="divide-ink-800 divide-y">
        {list.data?.map((s) => (
          <li key={s.name} className="flex items-baseline justify-between gap-4 py-2 text-sm">
            <span className="flex items-baseline gap-2">
              <span className="bg-ink-800 text-ink-300 rounded px-1.5 py-0.5 text-[10px] uppercase">
                {s.kind === 'analysis' ? 'analysis' : 'map'}
              </span>
              <Link
                to={s.kind === 'analysis' ? `/snapshots/page/${s.name}` : `/snapshots/${s.name}`}
                className="text-sky-300 hover:underline"
              >
                {s.title}
              </Link>
            </span>
            <span className="text-ink-500 shrink-0 text-xs">
              {s.name} ·{' '}
              {s.png_saved_at ? (
                <a
                  href={api.snapshotPngUrl(s.name, s.png_saved_at)}
                  target="_blank"
                  rel="noreferrer"
                  className="hover:text-sky-300 hover:underline"
                >
                  PNG {s.png_saved_at.slice(0, 16).replace('T', ' ')}
                </a>
              ) : (
                'not exported'
              )}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function SnapshotView({ name }: { name: string }) {
  const snap = useSnapshot(name)
  const aoi = useAoi(2)
  const [basemap, setBasemap] = useState<boolean | null>(null)
  const [map, setMap] = useState<maplibregl.Map | null>(null)
  const save = useSaveSnapshotPng(name)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    basemapAvailable().then((ok) => live && setBasemap(ok))
    return () => {
      live = false
    }
  }, [])

  const exportPng = useCallback(async () => {
    if (!map || !snap.data) return
    setError(null)
    // Wait for every tile and label to finish drawing before copying the map canvas.
    if (!map.loaded()) await new Promise((resolve) => map.once('idle', resolve))
    const canvas = document.createElement('canvas')
    canvas.width = SHEET.w * EXPORT_SCALE
    canvas.height = SHEET.h * EXPORT_SCALE
    const ctx = canvas.getContext('2d')
    if (!ctx) return setError('This browser cannot draw the export canvas.')
    ctx.scale(EXPORT_SCALE, EXPORT_SCALE)
    drawSheet(ctx, snap.data, { mapImage: map.getCanvas(), generated: stamp() })
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/png'))
    if (!blob) return setError('The export canvas produced no image.')
    save.mutate(blob)
  }, [map, snap.data, save])

  if (snap.isError) {
    return (
      <div className="p-6 text-sm">
        <p className="text-rose-400">{String(snap.error)}</p>
        <Link to="/snapshots" className="text-sky-300 hover:underline">
          All snapshots
        </Link>
      </div>
    )
  }
  if (!snap.data) return <p className="text-ink-500 p-6 text-sm">Loading snapshot…</p>

  return (
    <div className="space-y-4 p-6">
      <div className="flex flex-wrap items-center gap-3">
        <Link to="/snapshots" className="text-sm text-sky-300 hover:underline">
          All snapshots
        </Link>
        <button
          type="button"
          onClick={exportPng}
          disabled={!map || save.isPending}
          className="bg-ink-700 text-ink-100 hover:bg-ink-500 rounded px-3 py-1 text-sm disabled:opacity-50"
        >
          {save.isPending
            ? 'Exporting…'
            : `Export PNG (${SHEET.w * EXPORT_SCALE}×${SHEET.h * EXPORT_SCALE})`}
        </button>
        <span className="text-ink-500 text-xs" role="status">
          {save.data
            ? `Saved ${save.data.path} (${Math.round(save.data.bytes / 1024)} KB)`
            : save.isError
              ? `Export failed: ${String(save.error)}`
              : (error ?? 'Drag or zoom the map to frame it, then export.')}
        </span>
      </div>
      <div className="overflow-auto">
        <Sheet snapshot={snap.data} basemap={basemap} aoi={aoi.data} onMap={setMap} />
      </div>
      <Records snapshot={snap.data} />
    </div>
  )
}

function Sheet({
  snapshot,
  basemap,
  aoi,
  onMap,
}: {
  snapshot: Snapshot
  basemap: boolean | null
  aoi: Parameters<typeof SnapshotMap>[0]['aoi']
  onMap: (map: maplibregl.Map | null) => void
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [overflow, setOverflow] = useState(false)
  useEffect(() => {
    const el = canvas.current
    const ctx = el?.getContext('2d')
    if (!el || !ctx) return
    const dpr = window.devicePixelRatio || 1
    el.width = SHEET.w * dpr
    el.height = SHEET.h * dpr
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    // Fonts may load after the first paint; redraw once they are ready.
    const draw = () => setOverflow(drawSheet(ctx, snapshot, { generated: stamp() }).overflow)
    draw()
    void document.fonts?.ready.then(draw)
  }, [snapshot])
  return (
    <div className="relative" style={{ width: SHEET.w, height: SHEET.h }}>
      <canvas
        ref={canvas}
        style={{ width: SHEET.w, height: SHEET.h }}
        className="absolute inset-0"
        aria-hidden="true"
      />
      <div className="absolute" style={{ left: MAP_RECT.x, top: MAP_RECT.y }}>
        {basemap !== null && (
          <SnapshotMap snapshot={snapshot} aoi={aoi} basemap={basemap} onMap={onMap} />
        )}
      </div>
      {overflow && (
        <p className="absolute top-8 right-4 rounded bg-amber-900/80 px-2 py-1 text-xs text-amber-200">
          Text runs past its space; shorten the spec.
        </p>
      )}
    </div>
  )
}

/** The panel's text as a table, with links to the records (the sheet itself is a canvas). */
function Records({ snapshot }: { snapshot: Snapshot }) {
  const label = new Map(snapshot.spec.categories.map((c) => [c.key, c.label]))
  return (
    <section aria-label="Records on this snapshot">
      <h2 className="text-ink-300 mb-2 text-sm font-semibold">{snapshot.spec.title}</h2>
      <table className="w-full text-left text-xs">
        <thead className="text-ink-500">
          <tr>
            <th className="py-1 pr-2">#</th>
            <th className="pr-2">Category</th>
            <th className="pr-2">Text</th>
            <th className="pr-2">Record</th>
            <th>Located</th>
          </tr>
        </thead>
        <tbody className="divide-ink-800 text-ink-100 divide-y">
          {snapshot.items.map((i) => (
            <tr key={`${i.n}-${i.category}`}>
              <td
                className="py-1 pr-2 font-semibold"
                style={{ color: SNAPSHOT_INK[colorOf(snapshot, i.category)] }}
              >
                {i.n}
              </td>
              <td className="pr-2">{label.get(i.category)}</td>
              <td className="pr-2">{i.text}</td>
              <td className="pr-2">
                {i.record?.kind === 'cluster' ? (
                  <Link to={`/clusters/${i.record.id}`} className="text-sky-300 hover:underline">
                    cluster {i.record.id}
                  </Link>
                ) : i.record ? (
                  `${i.record.kind} ${i.record.id}`
                ) : (
                  '—'
                )}
              </td>
              <td className="text-ink-300">
                {i.state_level ? 'state only' : i.at ? 'place named in the record' : 'as geocoded'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {snapshot.acled && (
        <p className="text-ink-500 mt-2 text-xs">
          Contains events from ACLED (Armed Conflict Location &amp; Event Data), acleddata.com.
        </p>
      )}
    </section>
  )
}

const stamp = () => `Generated ${new Date().toISOString().slice(0, 16).replace('T', ' ')} UTC`
