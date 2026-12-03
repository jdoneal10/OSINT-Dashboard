import * as maplibregl from 'maplibre-gl'
import type { GeoJSONSource } from 'maplibre-gl'
import { Protocol } from 'pmtiles'
import { useEffect, useRef } from 'react'
import type { AreaProps, ReferenceCollection, Snapshot } from '../../api/types'
import { buildOverlay, EXPORT_SCALE, MAP_RECT } from '../../lib/snapshot'
import { basemapStyle, fallbackStyle } from './basemap'

interface Props {
  snapshot: Snapshot
  aoi?: ReferenceCollection<AreaProps>
  basemap: boolean
  /** The map once its style and overlays are loaded (null when it unmounts). */
  onMap: (map: maplibregl.Map | null) => void
}

let protocolRegistered = false
function ensurePmtilesProtocol() {
  if (protocolRegistered) return
  maplibregl.addProtocol('pmtiles', new Protocol().tile)
  protocolRegistered = true
}

const EMPTY: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] }
const FONT = ['Noto Sans Medium']
const ITALIC = ['Noto Sans Italic']
const DASH = ['==', ['get', 'dashed'], true] as maplibregl.FilterSpecification
const SOLID = ['!=', ['get', 'dashed'], true] as maplibregl.FilterSpecification
const COLOR = ['get', 'color'] as maplibregl.ExpressionSpecification

function aoiLines(aoi?: ReferenceCollection<AreaProps>): GeoJSON.FeatureCollection {
  if (!aoi) return EMPTY
  return {
    type: 'FeatureCollection',
    features: aoi.features
      .filter((f) => f.geometry)
      .map((f) => ({
        type: 'Feature',
        geometry: f.geometry as GeoJSON.Geometry,
        properties: { country: f.properties.country_iso3 },
      })),
  }
}

function addLayers(map: maplibregl.Map, snapshot: Snapshot) {
  const o = buildOverlay(snapshot)
  map.addSource('snap-aoi', { type: 'geojson', data: EMPTY })
  map.addLayer({
    id: 'snap-aoi-line',
    type: 'line',
    source: 'snap-aoi',
    paint: {
      'line-color': ['match', ['get', 'country'], 'MEX', '#f59e0b', '#38bdf8'],
      'line-width': 0.8,
      'line-opacity': 0.45,
    },
  })
  for (const [id, data] of Object.entries(o)) map.addSource(`snap-${id}`, { type: 'geojson', data })
  map.addLayer({
    id: 'snap-areas',
    type: 'line',
    source: 'snap-areas',
    paint: { 'line-color': COLOR, 'line-width': 2, 'line-dasharray': [3, 2] },
  })
  map.addLayer({
    id: 'snap-arrows-dashed',
    type: 'line',
    source: 'snap-arrows',
    filter: DASH,
    paint: { 'line-color': COLOR, 'line-width': 2.4, 'line-dasharray': [3, 2] },
  })
  map.addLayer({
    id: 'snap-arrows',
    type: 'line',
    source: 'snap-arrows',
    filter: SOLID,
    paint: { 'line-color': COLOR, 'line-width': 2.6 },
  })
  map.addLayer({
    id: 'snap-heads',
    type: 'fill',
    source: 'snap-heads',
    paint: { 'fill-color': COLOR },
  })
  map.addLayer({
    id: 'snap-leaders',
    type: 'line',
    source: 'snap-leaders',
    paint: { 'line-color': COLOR, 'line-width': 1.2, 'line-opacity': 0.9 },
  })
  map.addLayer({
    id: 'snap-points',
    type: 'circle',
    source: 'snap-points',
    paint: {
      'circle-radius': 5,
      'circle-color': ['get', 'fill'],
      'circle-stroke-color': COLOR,
      'circle-stroke-width': 2,
    },
  })
  map.addLayer({
    id: 'snap-badges',
    type: 'circle',
    source: 'snap-badges',
    paint: {
      'circle-radius': 11,
      'circle-color': ['get', 'fill'],
      'circle-stroke-color': COLOR,
      'circle-stroke-width': 2,
    },
  })
  map.addLayer({
    id: 'snap-badge-text',
    type: 'symbol',
    source: 'snap-badges',
    layout: {
      'text-field': ['get', 'n'],
      'text-font': FONT,
      'text-size': 12,
      'text-allow-overlap': true,
      'text-ignore-placement': true,
    },
    paint: { 'text-color': ['get', 'text'] },
  })
  map.addLayer({
    id: 'snap-labels',
    type: 'symbol',
    source: 'snap-labels',
    layout: {
      'text-field': ['get', 'text'],
      'text-font': ITALIC,
      'text-size': 13,
      'text-max-width': 30,
      'text-allow-overlap': true,
    },
    paint: { 'text-color': COLOR, 'text-halo-color': '#0b0f14', 'text-halo-width': 1.5 },
  })
}

/**
 * The dashboard's local basemap with a snapshot's annotations. Rendered at the export's
 * pixel ratio and with a preserved drawing buffer, so the export copies it at full resolution.
 */
export default function SnapshotMap({ snapshot, aoi, basemap, onMap }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const onMapRef = useRef(onMap)
  useEffect(() => {
    onMapRef.current = onMap
  }, [onMap])

  useEffect(() => {
    if (!container.current) return
    ensurePmtilesProtocol()
    const origin = window.location.origin
    const map = new maplibregl.Map({
      container: container.current,
      style: basemap ? basemapStyle(origin) : fallbackStyle(origin),
      bounds: snapshot.spec.bounds,
      fitBoundsOptions: { padding: 8 },
      pixelRatio: Math.max(EXPORT_SCALE, window.devicePixelRatio || 1),
      canvasContextAttributes: { preserveDrawingBuffer: true, antialias: true },
      attributionControl: false,
    })
    map.on('load', () => {
      addLayers(map, snapshot)
      mapRef.current = map
      onMapRef.current(map)
    })
    return () => {
      onMapRef.current(null)
      mapRef.current = null
      map.remove()
    }
  }, [basemap, snapshot])

  useEffect(() => {
    const src = mapRef.current?.getSource('snap-aoi') as GeoJSONSource | undefined
    src?.setData(aoiLines(aoi))
  })

  return (
    <div
      ref={container}
      style={{ width: MAP_RECT.w, height: MAP_RECT.h }}
      aria-label="Snapshot map"
      role="region"
    />
  )
}
