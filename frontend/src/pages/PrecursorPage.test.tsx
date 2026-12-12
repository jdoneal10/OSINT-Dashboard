import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import type {
  PrecursorAnalysis,
  PrecursorCode,
  PrecursorTrade,
  RoleTotals,
  TradeEvent,
} from '../api/types'
import { routes } from '../router'
import { mockApi } from '../test/fetchMock'

vi.mock('../components/charts/Chart', () => ({
  default: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}))
vi.mock('../components/map/OperationalMap', () => ({ default: () => <div /> }))

const cite = [{ title: 'Synthetic', publisher: 'Test', url: 'https://example.org/', accessed: '2026-12-07' }] // prettier-ignore
const codes: PrecursorCode[] = [
  {
    hs_code: '2914.11', hs_specific: true, roles: ['essential'],
    items: [{ slug: 'acetone', name: 'Acetone', role: 'essential', ir: 4, cas_number: '67-64-1', control_status: 'EU category 3', notes: null, sources: cite }],
    mexico_reports: true, mirror_reports: ['USA'], mirror_gap: false, last_period: '2026-08-01', mexico_last_12m_usd: 1000,
  },
  {
    hs_code: '2933.37', hs_specific: true, roles: ['precursor'],
    items: [{ slug: 'npp', name: 'N-phenethyl-4-piperidone (NPP)', role: 'precursor', ir: 4, cas_number: '39742-60-4', control_status: 'EU category 1', notes: null, sources: cite }],
    mexico_reports: false, mirror_reports: ['USA'], mirror_gap: true, last_period: null, mexico_last_12m_usd: null,
  },
] // prettier-ignore
const trade: PrecursorTrade = {
  hs_code: '2914.11', measure: 'usd', unit: 'USD', periods: ['2024', '2025'],
  imports_by_partner: [{ name: 'USA', values: [10, 20] }],
  mexico_total: { name: 'Mexico, all partners', values: [12, 22] },
  mirror: [{ name: 'USA reports exports to Mexico', values: [11, 21] }],
  events: [],
  seizures: [{ id: 1, date: '2026-12-01', substance: 'precursor chemicals', quantity: 200, unit: 'l', state: 'Sonora' }],
  notices: ['Source: UN Comtrade. Country-level customs statistics.'],
} // prettier-ignore

const reform: TradeEvent = {
  slug: 'mx-lfcpq-reform', date: '2023-05-04', country: 'MEX', title: "Mexico's precursor-law reform in force",
  summary: 'Reform takes effect.', sources: [{ title: 'LFCPQ', publisher: 'Cámara de Diputados', url: 'https://example.org/lfcpq' }],
} // prettier-ignore
const analysis: PrecursorAnalysis = {
  hs_code: '2914.11',
  origin: {
    measure: 'usd', tested: ['CHN', 'IND'],
    quarters: ['2023-Q1', '2023-Q2', '2023-Q3', '2023-Q4', '2024-Q1', '2024-Q2', '2024-Q3', '2024-Q4'],
    shares: [{ name: 'CHN', values: [0.7, 0.7, 0.7, 0.7, 0.4, 0.4, 0.4, 0.4] }, { name: 'IND', values: [0.3, 0.3, 0.3, 0.3, 0.6, 0.6, 0.6, 0.6] }],
    changes: [{ partner: 'CHN', quarter: '2024-Q1', before: 0.7, after: 0.4 }],
    displacements: [{ partner: 'CHN', quarter: '2024-Q1', drop: -0.3, gains: [{ partner: 'IND', rise: 0.3 }] }],
  },
  mirror: [{ year: 2024, partner: 'IND', mexico_reported: 100000, partner_reported: 900000, ratio: 0.11, flag: true }],
  unit_values: {
    median_usd_per_kg: 2, rows: 30, years: [2024], yearly: [{ name: 'CHN', values: [2] }],
    outliers: [{ period: '2024-05', partner: 'IND', kg: 2000, usd: 200000, usd_per_kg: 100, z: 6 }],
  },
  events: [reform],
  notices: ['Source: UN Comtrade.'],
} // prettier-ignore
const role: RoleTotals = {
  role: 'drone_component', ir: 8, measure: 'usd', unit: 'USD', codes: ['8806', '8507.60'],
  years: [2025, 2026], partial_years: [2026],
  imports_by_partner: [{ name: 'CHN', values: [5, 3] }],
  by_code: [{ hs_code: '8507.60', names: ['Lithium-ion batteries'], total: 90 }, { hs_code: '8806', names: ['Unmanned aircraft'], total: 10 }],
  mirror: [], events: [], notices: [],
} // prettier-ignore

function renderAt(path: string) {
  const fetchMock = mockApi({
    '/health': { status: 'ok', version: '0', db: 'ok', postgis_version: '3.5', worker_last_heartbeat: null },
    '/llm/usage': { month: '2026-12-01', spent_usd: 1, cap_usd: 75, pause_threshold_usd: 60, paused: false, calls: 1, failed_calls: 0, quarantined: 0, by_stage: [] },
    '/precursors/codes': codes,
    '/precursors/trade': trade,
    '/precursors/analysis': analysis,
    '/precursors/roles': role,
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

describe('Precursor panel', () => {
  it('groups codes, flags mirror gaps and shows the Comtrade source and caveats', async () => {
    const { fetchMock } = renderAt('/precursors')
    expect(await screen.findByText('Precursor chemicals · IR 4')).toBeInTheDocument()
    expect(screen.getByText('mirror only')).toBeInTheDocument()
    expect(await screen.findByRole('img', { name: /Trade under HS 2914.11/ })).toBeInTheDocument()
    expect(screen.getByText(/Sonora/)).toBeInTheDocument()
    expect(screen.getAllByText(/Source: UN Comtrade/).length).toBeGreaterThan(0)

    fireEvent.click(screen.getByRole('button', { name: /2933\.37/ }))
    expect(
      await screen.findByText(/A cue to examine, not evidence of\s+diversion/),
    ).toBeInTheDocument()
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([u]) => String(u).includes('hs=2933.37'))).toBe(true),
    )
  })

  it('shows origin shifts, flagged mirror gaps, price outliers and cited events', async () => {
    renderAt('/precursors')
    expect(await screen.findByText(/rose at the same time: IND \+30 pts/)).toBeInTheDocument()
    expect(screen.getByText('(gap)')).toBeInTheDocument()
    expect(screen.getByText('50')).toBeInTheDocument() // 100 USD/kg is 50 times the median
    expect(screen.getByText(/Mexico's precursor-law reform in force/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Cámara de Diputados' })).toHaveAttribute(
      'href',
      'https://example.org/lfcpq',
    )
  })

  it('totals a role across its codes and says which codes carry it', async () => {
    const { fetchMock } = renderAt('/precursors')
    expect(await screen.findByText('Lithium-ion batteries')).toBeInTheDocument()
    expect(screen.getByText('90%')).toBeInTheDocument()
    expect(screen.getByText(/Partial year .*: 2026/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Role'), { target: { value: 'firearm' } })
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([u]) => String(u).includes('/precursors/roles/firearm')),
      ).toBe(true),
    )
  })
})
