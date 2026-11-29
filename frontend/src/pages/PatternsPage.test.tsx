import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import type { EventDetail, PatternCandidates } from '../api/types'
import { routes } from '../router'
import { mockApi } from '../test/fetchMock'

vi.mock('../components/map/OperationalMap', () => ({ default: () => <div /> }))

const candidates: PatternCandidates = {
  items: [
    {
      id: 1,
      topic: 'uxs',
      kind: 'first',
      key: 'platform:fpv',
      scope: '',
      label: 'First reported: platform fpv',
      score: 2,
      evidence: {
        records: 2,
        acled_records: 1,
        independent_sources: 2,
        outlets: ['el norte', 'synthetic press'],
        places: 2,
        dates: 2,
        first_seen: '2026-10-04',
        last_seen: '2026-11-18',
        event_ids: [11, 12],
        document_ids: [9],
      },
      as_of: '2026-11-28',
      active: true,
      status: 'new',
      first_detected_at: '2026-11-28T15:00:00Z',
      last_detected_at: '2026-11-28T15:00:00Z',
    },
    {
      id: 2,
      topic: 'energy',
      kind: 'share_shift',
      key: 'grid:deliberate_outage_or_sabotage',
      scope: '',
      label: 'Rising share: grid deliberate outage or sabotage',
      score: 3.5,
      evidence: {
        records: 26,
        independent_sources: 6,
        places: 15,
        dates: 1,
        first_seen: '2024-07-20',
        last_seen: '2024-07-20',
        event_ids: [21],
        document_ids: [],
        recent_share: 0.6,
        baseline_share: 0.17,
      },
      as_of: '2026-11-28',
      active: true,
      status: 'watch',
      first_detected_at: '2026-11-28T15:00:00Z',
      last_detected_at: '2026-11-28T15:00:00Z',
    },
  ],
  as_of: '2026-11-28',
  acled_events: 1,
  term_baselines: {
    uxs: {
      news: { baseline: 3, recent: 28, needed: 100 },
      acled: { baseline: 284, recent: 0, needed: 100 },
    },
  },
  caveat: 'Candidates, not findings: patterns in what sources report.',
  thresholds: 'Each candidate rests on at least 2 independent sources.',
}

const event: EventDetail = {
  id: 11,
  source: 'acled',
  source_key: 'MEX1',
  source_url: null,
  retrieved_at: '2026-11-19T13:00:00Z',
  confidence: 0.6,
  event_date: '2026-11-18',
  event_type: 'Strategic developments',
  sub_event_type: null,
  fatalities: 0,
  lon: -102.4,
  lat: 19.1,
  geo_precision: 2,
  time_precision: 1,
  admin1_code: 'MX-MIC',
  admin1_name: 'Michoacán',
  admin2_name: null,
  location_name: null,
  description: 'A synthetic FPV drone was seized.',
  credibility: 3,
  cluster_id: null,
  in_aoi: true,
  border_threat: null,
  evidence: null,
  actors: [],
  document_ids: [9],
}

function renderAt(path: string) {
  const fetchMock = mockApi({
    '/health': { status: 'ok', version: '0', db: 'ok', postgis_version: '3.5', worker_last_heartbeat: null },
    '/llm/usage': { month: '2026-11-01', spent_usd: 1, cap_usd: 75, pause_threshold_usd: 60, paused: false, calls: 1, failed_calls: 0, quarantined: 0, by_stage: [] },
    '/patterns/candidates': candidates,
    '/events/11': event,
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

describe('Emerging patterns', () => {
  it('lists candidates with their evidence, caveat and baselines', async () => {
    const { fetchMock } = renderAt('/patterns')
    expect(await screen.findByRole('heading', { name: 'Emerging patterns' })).toBeInTheDocument()
    expect(await screen.findByText(/Candidates, not findings/)).toBeInTheDocument()
    expect(screen.getByText('First reported: platform fpv')).toBeInTheDocument()
    expect(screen.getByText(/2 records · 2 sources · 2 places/)).toBeInTheDocument()
    expect(screen.getByText(/share 17% → 60%/)).toBeInTheDocument()
    expect(screen.getByText('watch')).toBeInTheDocument()
    expect(screen.getByText(/building: 3 of 100 older records/)).toBeInTheDocument()
    expect(screen.getByText(/ready: 284 older records/)).toBeInTheDocument()
    expect(screen.getByText(/rest partly on ACLED/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Emerging patterns' })).toHaveAttribute(
      'href',
      '/patterns',
    )

    // Expanding a candidate shows the records it rests on and how to promote it.
    fireEvent.click(screen.getByRole('button', { name: 'First reported: platform fpv' }))
    expect(screen.getByRole('link', { name: 'doc 9' })).toHaveAttribute('href', '/news/9')
    expect(screen.getByText(/el norte, synthetic press/)).toBeInTheDocument()
    expect(screen.getByText(/write it into framework §4/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'event 11' }))
    expect(await screen.findByRole('region', { name: 'Event detail' })).toBeInTheDocument()

    fireEvent.change(screen.getByRole('combobox', { name: 'Topic' }), {
      target: { value: 'energy' },
    })
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([u]) => String(u).includes('topic=energy'))).toBe(true),
    )
  })
})
