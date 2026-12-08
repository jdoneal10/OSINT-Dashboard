import type { LonLat, Snapshot, SnapshotColor } from '../api/types'

/**
 * Annotated map snapshots: overlay geometry for the map, and the sheet around it.
 *
 * The sheet (banners, title, panel, judgments, footer) is drawn on a canvas, both on screen
 * and in the export, so what the owner sees is what the PNG holds. Only the map itself is a
 * live MapLibre canvas; the export draws it into the map rectangle at the export's scale.
 */

/** The chart palette (backend app/reports/charts/style.py SERIES), by name. */
export const SNAPSHOT_COLORS: Record<SnapshotColor, string> = {
  blue: '#2a78d6',
  orange: '#eb6834',
  aqua: '#1baf7a',
  yellow: '#eda100',
  magenta: '#e87ba4',
  green: '#008300',
  violet: '#6250d6',
  red: '#e34948',
}

/** Brighter variants for strokes and text on the dark sheet. */
export const SNAPSHOT_INK: Record<SnapshotColor, string> = {
  blue: '#5b9cf0',
  orange: '#f28a5c',
  aqua: '#3fd09b',
  yellow: '#f5bd3a',
  magenta: '#f09cbd',
  green: '#3fb84f',
  violet: '#9384f0',
  red: '#f07170',
}

// Fixed by hard rule 7; a spec cannot change it.
export const CLASSIFICATION = 'UNCLASSIFIED — OPEN-SOURCE INFORMATION ONLY'
const BANNER_BG = '#007a33'
const BG = '#0b0f14'
const INK_100 = '#e6ebf1'
const INK_300 = '#a7b3c2'
const INK_500 = '#5b6b80'
const INK_700 = '#243041'
const FONT = "Inter, ui-sans-serif, system-ui, -apple-system, 'Segoe UI', sans-serif"

/** Sheet layout in CSS pixels; the export multiplies it by ``EXPORT_SCALE``. */
export const SHEET = { w: 1600, h: 900, banner: 22 }
// 900 × 610 matches the default bounds (lon -118.6 to -86.4, lat 14.2 to 34) in Web
// Mercator, so the map fills its frame without running past the local basemap extract.
export const MAP_RECT = { x: 16, y: 96, w: 900, h: 610 }
const PANEL = { x: 940, y: 96, w: 644 }
const BELOW = { x: 16, y: 724, w: 900 }
// The footer runs the full width above the bottom banner.
const FOOTER = { x: 16, w: 1568, line: 15 }
export const EXPORT_SCALE = 2

type Feature = GeoJSON.Feature<GeoJSON.Geometry, Record<string, unknown>>
const fc = (features: Feature[]): GeoJSON.FeatureCollection => ({
  type: 'FeatureCollection',
  features,
})

export function colorOf(snap: Snapshot, category: string | null): SnapshotColor {
  return snap.spec.categories.find((c) => c.key === category)?.color ?? 'blue'
}

/** Ellipse outline in degrees (lon, lat semi-axes), rotated counterclockwise. */
export function ellipseRing(center: LonLat, radius: [number, number], angle: number): LonLat[] {
  const rad = (angle * Math.PI) / 180
  const ring: LonLat[] = []
  for (let i = 0; i <= 72; i++) {
    const t = (i / 72) * 2 * Math.PI
    const x = radius[0] * Math.cos(t)
    const y = radius[1] * Math.sin(t)
    ring.push([
      center[0] + x * Math.cos(rad) - y * Math.sin(rad),
      center[1] + x * Math.sin(rad) + y * Math.cos(rad),
    ])
  }
  return ring
}

/** Quadratic curve from start to end; ``curve`` bends it sideways (-1 to 1). */
export function arcPoints(start: LonLat, end: LonLat, curve: number): LonLat[] {
  const [dx, dy] = [end[0] - start[0], end[1] - start[1]]
  const control: LonLat = [
    (start[0] + end[0]) / 2 - dy * curve * 0.5,
    (start[1] + end[1]) / 2 + dx * curve * 0.5,
  ]
  const pts: LonLat[] = []
  for (let i = 0; i <= 32; i++) {
    const t = i / 32
    const a = (1 - t) * (1 - t)
    const b = 2 * (1 - t) * t
    const c = t * t
    pts.push([
      a * start[0] + b * control[0] + c * end[0],
      a * start[1] + b * control[1] + c * end[1],
    ])
  }
  return pts
}

/** Arrowhead triangle at the end of a line, sized in degrees. */
export function arrowHead(points: LonLat[], maxSize = 0.45): LonLat[] {
  const tip = points[points.length - 1]
  const from = points[Math.max(0, points.length - 4)]
  const len = Math.hypot(tip[0] - from[0], tip[1] - from[1]) || 1
  const [ux, uy] = [(tip[0] - from[0]) / len, (tip[1] - from[1]) / len]
  // Short arrows get proportionally smaller heads.
  const span = Math.hypot(tip[0] - points[0][0], tip[1] - points[0][1])
  const size = Math.min(maxSize, span * 0.35)
  const base: LonLat = [tip[0] - ux * size, tip[1] - uy * size]
  const half = size * 0.45
  return [
    tip,
    [base[0] - uy * half, base[1] + ux * half],
    [base[0] + uy * half, base[1] - ux * half],
    tip,
  ]
}

export interface Overlay {
  areas: GeoJSON.FeatureCollection
  arrows: GeoJSON.FeatureCollection
  heads: GeoJSON.FeatureCollection
  leaders: GeoJSON.FeatureCollection
  points: GeoJSON.FeatureCollection
  badges: GeoJSON.FeatureCollection
  labels: GeoJSON.FeatureCollection
}

/** GeoJSON for every map annotation; colors travel as feature properties. */
export function buildOverlay(snap: Snapshot): Overlay {
  const ink = (category: string | null) => SNAPSHOT_INK[colorOf(snap, category)]
  const fill = (category: string | null) => SNAPSHOT_COLORS[colorOf(snap, category)]
  const line = (coordinates: LonLat[], props: Record<string, unknown>): Feature => ({
    type: 'Feature',
    geometry: { type: 'LineString', coordinates },
    properties: props,
  })
  const point = (coordinates: LonLat, props: Record<string, unknown>): Feature => ({
    type: 'Feature',
    geometry: { type: 'Point', coordinates },
    properties: props,
  })
  const arrows = snap.spec.arrows.map((a) => ({ a, pts: arcPoints(a.start, a.end, a.curve) }))
  return {
    areas: fc(
      snap.spec.areas.map((a) =>
        line(ellipseRing(a.center, a.radius, a.angle), { color: ink(a.category), dashed: true }),
      ),
    ),
    arrows: fc(arrows.map(({ a, pts }) => line(pts, { color: ink(a.category), dashed: a.dashed }))),
    heads: fc(
      arrows.map(({ a, pts }) => ({
        type: 'Feature',
        geometry: { type: 'Polygon', coordinates: [arrowHead(pts)] },
        properties: { color: ink(a.category) },
      })),
    ),
    leaders: fc(
      snap.items.map((i) =>
        line(
          [
            [i.lon, i.lat],
            [i.lon + i.badge[0], i.lat + i.badge[1]],
          ],
          { color: ink(i.category), dashed: false },
        ),
      ),
    ),
    points: fc(
      snap.items.map((i) =>
        point([i.lon, i.lat], {
          color: ink(i.category),
          fill: i.state_level ? BG : fill(i.category),
        }),
      ),
    ),
    badges: fc(
      snap.items.map((i) =>
        point([i.lon + i.badge[0], i.lat + i.badge[1]], {
          n: String(i.n),
          color: ink(i.category),
          fill: i.state_level ? BG : fill(i.category),
          text: i.state_level ? ink(i.category) : '#ffffff',
        }),
      ),
    ),
    labels: fc(snap.spec.labels.map((l) => point(l.at, { text: l.text, color: ink(l.category) }))),
  }
}

/** Greedy word wrap with canvas text metrics. */
export function wrapText(ctx: CanvasRenderingContext2D, text: string, width: number): string[] {
  const lines: string[] = []
  let line = ''
  for (const word of text.split(/\s+/).filter(Boolean)) {
    const next = line ? `${line} ${word}` : word
    if (line && ctx.measureText(next).width > width) {
      lines.push(line)
      line = word
    } else {
      line = next
    }
  }
  if (line) lines.push(line)
  return lines
}

const MAX_FOOTER_SOURCES = 6

export function footerText(snap: Snapshot): string[] {
  const shown = snap.sources.slice(0, MAX_FOOTER_SOURCES)
  const more = snap.sources.length - shown.length
  const sources = shown.join('; ') || 'none listed'
  const parts = [
    more > 0
      ? `Sources: ${sources}; and ${more} more (the dashboard's snapshot page lists every record).`
      : `Sources: ${sources}.`,
    "Locations at the source's precision; hollow markers are located only to the state. " +
      'Items are as reported, not established fact.',
  ]
  if (snap.acled) {
    parts.push('Contains events from ACLED (Armed Conflict Location & Event Data), acleddata.com.')
  }
  if (snap.spec.notes) parts.push(snap.spec.notes)
  parts.push('Basemap: © OpenStreetMap contributors, Protomaps. Boundaries: Natural Earth.')
  return parts
}

export interface DrawResult {
  /** The panel or the footer ran past its space: shorten the spec's text. */
  overflow: boolean
}

/**
 * Draw the sheet. With ``mapImage`` (the export) the map canvas is drawn into ``MAP_RECT``;
 * without it (on screen) that rectangle is left clear for the live map above it.
 */
export function drawSheet(
  ctx: CanvasRenderingContext2D,
  snap: Snapshot,
  opts: { mapImage?: CanvasImageSource; generated?: string } = {},
): DrawResult {
  const { w, h, banner } = SHEET
  ctx.fillStyle = BG
  ctx.fillRect(0, 0, w, h)
  ctx.textBaseline = 'alphabetic'

  for (const y of [0, h - banner]) {
    ctx.fillStyle = BANNER_BG
    ctx.fillRect(0, y, w, banner)
    ctx.fillStyle = '#ffffff'
    ctx.font = `600 12px ${FONT}`
    ctx.textAlign = 'center'
    ctx.fillText(CLASSIFICATION, w / 2, y + 15)
  }
  ctx.textAlign = 'left'

  ctx.fillStyle = INK_100
  ctx.font = `700 26px ${FONT}`
  ctx.fillText(snap.spec.title, 16, 60)
  ctx.fillStyle = INK_300
  ctx.font = `400 14px ${FONT}`
  ctx.fillText(snap.spec.subtitle, 16, 82)
  ctx.textAlign = 'right'
  ctx.fillStyle = INK_500
  ctx.font = `400 12px ${FONT}`
  ctx.fillText('Cartel OSINT Dashboard · map snapshot', w - 16, 60)
  if (opts.generated) ctx.fillText(opts.generated, w - 16, 78)
  ctx.textAlign = 'left'

  const m = MAP_RECT
  if (opts.mapImage) ctx.drawImage(opts.mapImage, m.x, m.y, m.w, m.h)
  else ctx.clearRect(m.x, m.y, m.w, m.h)
  ctx.strokeStyle = INK_700
  ctx.lineWidth = 1
  ctx.strokeRect(m.x - 0.5, m.y - 0.5, m.w + 1, m.h + 1)

  let overflow = false
  // Panel: legend, then one section per category in the spec's order.
  let y = PANEL.y + 12
  ctx.font = `400 12px ${FONT}`
  let x = PANEL.x
  // Wrap a legend entry to the next row before it would run past the panel's edge.
  const place = (label: string) => {
    const width = 14 + ctx.measureText(label).width
    if (x > PANEL.x && x + width > PANEL.x + PANEL.w) {
      x = PANEL.x
      y += 18
    }
    const at = x
    x += width + 16
    return at
  }
  for (const c of snap.spec.categories) {
    const at = place(c.label)
    ctx.fillStyle = SNAPSHOT_COLORS[c.color]
    ctx.beginPath()
    ctx.arc(at + 5, y - 4, 5, 0, 2 * Math.PI)
    ctx.fill()
    ctx.fillStyle = INK_300
    ctx.fillText(c.label, at + 14, y)
  }
  x = place('Located only to the state')
  ctx.strokeStyle = INK_300
  ctx.lineWidth = 1.5
  ctx.beginPath()
  ctx.arc(x + 5, y - 4, 4.5, 0, 2 * Math.PI)
  ctx.stroke()
  ctx.fillStyle = INK_300
  ctx.fillText('Located only to the state', x + 14, y)
  y += 28

  for (const c of snap.spec.categories) {
    const items = snap.items.filter((i) => i.category === c.key)
    if (!items.length) continue
    ctx.fillStyle = SNAPSHOT_INK[c.color]
    ctx.font = `700 12px ${FONT}`
    ctx.fillText(c.label.toUpperCase(), PANEL.x, y)
    y += 20
    for (const item of items) {
      ctx.font = `400 12.5px ${FONT}`
      const lines = wrapText(ctx, item.text, PANEL.w - 30)
      ctx.fillStyle = SNAPSHOT_INK[c.color]
      ctx.font = `700 12.5px ${FONT}`
      ctx.fillText(String(item.n), PANEL.x, y)
      ctx.fillStyle = INK_100
      ctx.font = `400 12.5px ${FONT}`
      for (const l of lines) {
        ctx.fillText(l, PANEL.x + 26, y)
        y += 17
      }
      y += 5
    }
    y += 8
  }
  // Footer first: its height sets how far the panel and the judgments may run.
  ctx.font = `400 11px ${FONT}`
  const footer = wrapText(ctx, footerText(snap).join(' '), FOOTER.w)
  const footerTop = h - banner - 10 - (footer.length - 1) * FOOTER.line - 12
  if (y - 17 > footerTop - 8) overflow = true

  // Key judgments under the map.
  let jy = BELOW.y + 14
  if (snap.spec.judgments.length) {
    ctx.fillStyle = INK_100
    ctx.font = `700 12px ${FONT}`
    ctx.fillText('KEY JUDGMENTS', BELOW.x, jy)
    jy += 20
    ctx.font = `400 13px ${FONT}`
    for (const j of snap.spec.judgments) {
      const lines = wrapText(ctx, j, BELOW.w - 20)
      ctx.fillText('•', BELOW.x, jy)
      for (const l of lines) {
        ctx.fillText(l, BELOW.x + 14, jy)
        jy += 18
      }
      jy += 2
    }
  }
  if (jy - 18 > footerTop - 8) overflow = true

  ctx.strokeStyle = INK_700
  ctx.lineWidth = 1
  ctx.beginPath()
  ctx.moveTo(FOOTER.x, footerTop)
  ctx.lineTo(FOOTER.x + FOOTER.w, footerTop)
  ctx.stroke()
  ctx.fillStyle = INK_500
  ctx.font = `400 11px ${FONT}`
  let fy = footerTop + 16
  for (const l of footer) {
    ctx.fillText(l, FOOTER.x, fy)
    fy += FOOTER.line
  }
  return { overflow }
}
