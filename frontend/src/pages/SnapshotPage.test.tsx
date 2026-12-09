import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Snapshot, SnapshotSummary } from '../api/types'
import { arcPoints, arrowHead, buildOverlay, ellipseRing, footerText } from '../lib/snapshot'
import { routes } from '../router'
import { mockApi } from '../test/fetchMock'

vi.mock('../components/map/SnapshotMap', () => ({
  default: () => <div role="region" aria-label="Snapshot map" />,
}))

const snapshot: Snapshot = {
  name: 'synthetic',
  spec: {
    title: 'Synthetic snapshot',
    subtitle: 'Notional records',
    bounds: [
      [-118.5, 14],
      [-86.5, 34],
    ],
    categories: [
      { key: 'drones', label: 'Drone activity', color: 'violet' },
      { key: 'watch', label: 'Watch next', color: 'blue' },
    ],
    areas: [{ category: 'watch', center: [-108.7, 25.7], radius: [0.9, 0.6], angle: 30 }],
    arrows: [{ category: 'watch', start: [-106.5, 15.4], end: [-102.3, 17.9], curve: 0.2, dashed: true }],
    labels: [{ text: 'Notional push?', at: [-106, 20], category: 'watch' }],
    judgments: ['A notional judgment.'],
    notes: '',
  },
  items: [
    { n: 1, category: 'drones', text: 'Notional drone attack [1]', record: { kind: 'event', id: 1 }, at: null, badge: [0.8, 0.6], lon: -102.29, lat: 18.36, state_level: false, source: 'dataminr' },
    { n: 2, category: 'watch', text: 'Notional cluster [cluster 7]', record: { kind: 'cluster', id: 7 }, at: null, badge: [-1, 0.5], lon: -108.47, lat: 25.56, state_level: true, source: 'acled' },
  ],
  sources: ['ACLED', 'Dataminr'],
  acled: true,
  png_saved_at: null,
} // prettier-ignore

const list: SnapshotSummary[] = [
  { name: 'synthetic', title: 'Synthetic snapshot', kind: 'map', modified: '2026-12-02T20:00:00Z', png_saved_at: null },
  { name: 'synthetic-p2', title: 'Synthetic analysis page', kind: 'analysis', modified: '2026-12-02T21:00:00Z', png_saved_at: '2026-12-02T21:05:00Z' },
] // prettier-ignore

function renderAt(path: string) {
  const fetchMock = mockApi({
    '/health': { status: 'ok', version: '0', db: 'ok', postgis_version: '3.5', worker_last_heartbeat: null },
    '/llm/usage': { month: '2026-12-01', spent_usd: 1, cap_usd: 75, pause_threshold_usd: 60, paused: false, calls: 1, failed_calls: 0, quarantined: 0, by_stage: [] },
    '/reference/aoi': { type: 'FeatureCollection', features: [] },
    '/snapshots/synthetic-p2/render': { path: 'data/snapshots/synthetic-p2.png', bytes: 2048 },
    '/snapshots/synthetic': snapshot,
    '/snapshots': list,
  }) // prettier-ignore
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return { fetchMock }
}

describe('map snapshots', () => {
  beforeEach(() => {
    // jsdom has no canvas: the sheet draws nothing, and the records table carries the text.
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
  })

  it('lists the specs in data/snapshots', async () => {
    renderAt('/snapshots')
    expect(await screen.findByRole('link', { name: 'Synthetic snapshot' })).toHaveAttribute(
      'href',
      '/snapshots/synthetic',
    )
    expect(screen.getByText(/not exported/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Synthetic analysis page' })).toHaveAttribute(
      'href',
      '/snapshots/page/synthetic-p2',
    )
    expect(screen.getByRole('link', { name: 'PNG 2026-12-02 21:05' })).toHaveAttribute(
      'href',
      expect.stringContaining('/api/snapshots/synthetic-p2/png'),
    )
  })

  it('shows an analysis page and renders it again on request', async () => {
    const { fetchMock } = renderAt('/snapshots/page/synthetic-p2')
    expect(await screen.findByRole('img', { name: 'Synthetic analysis page' })).toHaveAttribute(
      'src',
      expect.stringContaining('/api/snapshots/synthetic-p2/png'),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Render again from current data' }))
    expect(
      await screen.findByText(/Saved data\/snapshots\/synthetic-p2\.png \(2 KB\)/),
    ).toBeInTheDocument()
    const call = fetchMock.mock.calls.find(([u]) => String(u).endsWith('/synthetic-p2/render'))
    expect(call?.[1]?.method).toBe('POST')
  })

  it('shows the records with their precision and ACLED attribution', async () => {
    renderAt('/snapshots/synthetic')
    const table = await screen.findByRole('region', { name: 'Records on this snapshot' })
    expect(within(table).getByText('Notional drone attack [1]')).toBeInTheDocument()
    expect(within(table).getByText('state only')).toBeInTheDocument()
    expect(within(table).getByRole('link', { name: 'cluster 7' })).toHaveAttribute(
      'href',
      '/clusters/7',
    )
    expect(within(table).getByText(/acleddata\.com/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Export PNG \(3200×1800\)/ })).toBeDisabled()
  })
})

describe('snapshot geometry', () => {
  it('builds closed ellipses, curved arrows and their heads', () => {
    const ring = ellipseRing([-100, 20], [1, 0.5], 0)
    expect(ring[0][0]).toBeCloseTo(ring[ring.length - 1][0])
    expect(Math.max(...ring.map((p) => p[0]))).toBeCloseTo(-99)
    const arc = arcPoints([0, 0], [10, 0], 0.5)
    expect(arc[0]).toEqual([0, 0])
    expect(arc[arc.length - 1]).toEqual([10, 0])
    expect(Math.max(...arc.map((p) => p[1]))).toBeGreaterThan(0)
    const head = arrowHead(arc)
    expect(head[0]).toEqual([10, 0])
    expect(head).toHaveLength(4)
  })

  it('draws state-level items hollow and keeps every item', () => {
    const o = buildOverlay(snapshot)
    expect(o.badges.features).toHaveLength(2)
    expect(o.badges.features[1].properties?.fill).toBe('#0b0f14')
    expect(o.badges.features[0].properties?.text).toBe('#ffffff')
    expect(o.heads.features).toHaveLength(1)
  })

  it('credits ACLED and the basemap in the footer', () => {
    const text = footerText(snapshot).join(' ')
    expect(text).toMatch(/acleddata\.com/)
    expect(text).toMatch(/OpenStreetMap/)
    expect(footerText({ ...snapshot, acled: false }).join(' ')).not.toMatch(/acleddata/)
  })
})
