import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import type { FirearmTraces, RouteFamily, RouteIndicator } from '../api/types'
import { routes } from '../router'
import { mockApi } from '../test/fetchMock'

vi.mock('../components/charts/Chart', () => ({
  default: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}))
vi.mock('../components/map/OperationalMap', () => ({ default: () => <div /> }))

const families: RouteFamily[] = [
  { slug: 'cbp-seizures-ports', label: 'CBP drug seizures at ports of entry (land), by field office', unit: 'seizure events', groups: ['Fentanyl', 'Cocaine'], group_names: { Fentanyl: 'Fentanyl', Cocaine: 'Cocaine' } },
  { slug: 'news-seizure-methods', label: 'News-reported seizures in Mexico, by stated conveyance', unit: 'seizures', groups: ['all', 'MX-SON'], group_names: { all: 'All of Mexico', 'MX-SON': 'Sonora' } },
] // prettier-ignore

const months = Array.from({ length: 24 }, (_, i) => `${2024 + Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, '0')}-01`) // prettier-ignore
const cbp: RouteIndicator = {
  family: families[0], group: 'Fentanyl', months, totals: months.map(() => 10),
  nodes: [
    { slug: 'ofo-tucson', name: 'Tucson Field Office', tested: true, shares: months.map((_, i) => (i < 12 ? 0.6 : 0.3)), weight_shares: months.map(() => 0.5) },
    { slug: 'ofo-san-diego', name: 'San Diego Field Office', tested: true, shares: months.map((_, i) => (i < 12 ? 0.4 : 0.7)), weight_shares: months.map(() => 0.5) },
    { slug: 'ofo-laredo', name: 'Laredo Field Office', tested: false, shares: months.map(() => 0), weight_shares: null },
  ],
  changes: [{ node: 'ofo-tucson', month: '2025-01-01', before: 0.6, after: 0.3, delta: -0.3 }],
  displacements: [{ node: 'ofo-tucson', month: '2025-01-01', drop: -0.3, gains: [['ofo-san-diego', 0.3]] }],
  method: 'Each node’s share of the family’s monthly total.',
  notices: ['Uses U.S. Customs and Border Protection public data; not endorsed by CBP.'],
} // prettier-ignore
const methods: RouteIndicator = {
  family: families[1], group: 'all', months: ['2026-11-01', '2026-12-01'], totals: [4, 6],
  nodes: [{ slug: 'parcel_or_courier', name: 'Parcel or courier', tested: false, shares: [0.5, 0.8], weight_shares: null }],
  changes: [], displacements: [], method: 'Each node’s share.',
  notices: ['News-reported drug and precursor seizures.', '8 of 20 drug and precursor seizures in Mexico since 2026-11-01 (40%) state a conveyance; the shares cover only those.'],
} // prettier-ignore

const traces: FirearmTraces = {
  title: 'Firearms Trace Data: Mexico - 2020-2025', as_of: '2027-03-30',
  url: 'https://www.atf.gov/firearms/report/firearms-trace-data/firearms-trace-data-mexico-2020-2025',
  editions: ['2027-03-30', '2026-03-27'], years: [2024, 2025], totals: [26759, 32150],
  us_sourced_share: [0.7, 0.71],
  source: [
    { category: 'us_manufactured', label: 'Manufactured in the United States', values: [13349, 16410] },
    { category: 'us_imported', label: 'Imported into the United States', values: [5369, 6411] },
    { category: 'non_us_manufacturer', label: 'Non-U.S. Manufacturer', values: [4028, 4330] },
    { category: 'undetermined_origin', label: 'Undetermined Country of Origin', values: [4013, 4999] },
  ],
  types: [
    { category: 'pistol', label: 'Pistols', values: [13095, 14950] },
    { category: 'rifle', label: 'Rifles', values: [9941, 12669] },
  ],
  previous: { as_of: '2026-03-27', totals: { '2024': 26759, '2025': 32144 } },
  caveats: ['ATF: firearms selected for tracing are not a random sample.'],
  attribution: 'Source: ATF, Firearms Trace Data: Mexico - 2020-2025 (as of 30 March 2027).',
} // prettier-ignore

function renderAt(
  path: string,
  indicator: RouteIndicator,
  firearms?: FirearmTraces,
  extra: Record<string, unknown> = {},
) {
  const fetchMock = mockApi({
    '/health': { status: 'ok', version: '0', db: 'ok', postgis_version: '3.5', worker_last_heartbeat: null },
    '/llm/usage': { month: '2026-12-01', spent_usd: 1, cap_usd: 75, pause_threshold_usd: 60, paused: false, calls: 1, failed_calls: 0, quarantined: 0, by_stage: [] },
    '/routes/families': families,
    '/routes/indicators': indicator,
    ...(firearms ? { '/firearms/traces': firearms } : {}),
    ...extra,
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

describe('Route view', () => {
  it('lists change points with the nodes that rose and the untested nodes', async () => {
    const { fetchMock } = renderAt('/routes', cbp)
    expect(await screen.findByText('San Diego Field Office +30 pts')).toBeInTheDocument()
    expect(screen.getByText('−30 pts')).toBeInTheDocument()
    expect(
      screen.getByText(/Not tested \(mean share under 2%\): Laredo Field Office/),
    ).toBeInTheDocument()
    expect(screen.getByText(/not endorsed by CBP/)).toBeInTheDocument()
    expect(
      screen.getByText(/No security-force positions, checkpoints or patrols/),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('Share of')).toBeInTheDocument() // CBP seizures carry weight shares
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([u]) => String(u).includes('family=cbp-seizures-ports&group=Fentanyl')),
      ).toBe(true),
    ) // prettier-ignore

    fireEvent.change(screen.getByLabelText('Group'), { target: { value: 'Cocaine' } })
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([u]) => String(u).includes('group=Cocaine'))).toBe(true),
    )
  })

  it('shows the method mix with its coverage and no change points', async () => {
    renderAt('/routes?family=news-seizure-methods&group=MX-SON', methods)
    expect(await screen.findByText('Share of stated methods')).toBeInTheDocument()
    expect(screen.getAllByText(/8 of 20 drug and precursor seizures/).length).toBeGreaterThan(0)
    expect(screen.getByText(/too short for change points/)).toBeInTheDocument()
    expect(screen.getByLabelText('Group')).toHaveValue('MX-SON')
    expect(screen.queryByLabelText('Share of')).not.toBeInTheDocument()
  })

  it('shows southbound firearms traces with shares and revisions', async () => {
    renderAt('/routes', cbp, traces)
    expect(await screen.findByText('Southbound firearms (IR 5)')).toBeInTheDocument()
    expect(await screen.findByText('32,150')).toBeInTheDocument()
    expect(screen.getByText('71.0%')).toBeInTheDocument() // U.S.-sourced share, 2025
    expect(screen.getByText('39.4%')).toBeInTheDocument() // rifles, 12,669 of 32,150
    expect(screen.getByText('Revised since 27 Mar 2026')).toBeInTheDocument()
    expect(screen.getByText('+6')).toBeInTheDocument()
    expect(screen.getByText('unchanged')).toBeInTheDocument()
    expect(screen.getByText(/not a random sample/)).toBeInTheDocument()
    expect(
      screen.getByRole('img', { name: 'Traced firearms by source, share by year' }),
    ).toBeInTheDocument()
  })

  it('lists state-linked operators at corridor nodes as context', async () => {
    const site = {
      id: 1, name: 'Synthetic Container Terminal', actor_name: 'Synthetic Ports',
      actor_nation: 'China', actor_type: null, category: 'Transportation', subcategory: 'Port',
      status: 'Completed', city: 'Manzanillo', location_precision: 'Building/Point',
      source_title: 'Example Wire', source_url: 'https://example.org/terminal', n_sources: 3,
      distance_km: 1.1,
    } // prettier-ignore
    renderAt('/routes', cbp, undefined, {
      '/strategic/corridor-nodes': {
        radius_km: 10,
        nodes: [{ slug: 'mx-port-manzanillo', name: 'Port of Manzanillo', node_type: 'seaport', sites: [site] }],
        attribution: 'State-linked sites: Pixtoday (PiX) compilation.',
        notice: 'Context, not TCO activity: not evidence of trafficking.',
      },
    }) // prettier-ignore
    expect(await screen.findByText('Synthetic Container Terminal')).toBeInTheDocument()
    expect(screen.getByText('Port of Manzanillo')).toBeInTheDocument()
    expect(screen.getByText('1.1 km')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '3' })).toHaveAttribute(
      'href',
      'https://example.org/terminal',
    )
    expect(screen.getByText(/not evidence of trafficking/)).toBeInTheDocument()
  })

  it('says how to load ATF data when no edition is imported', async () => {
    renderAt('/routes', cbp)
    expect(await screen.findByText(/No ATF trace edition is loaded/)).toBeInTheDocument()
  })
})
