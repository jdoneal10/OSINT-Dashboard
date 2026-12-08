import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import type { PrecursorCode, PrecursorTrade } from '../api/types'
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
  gaps: [{ year: 2025, partner: 'USA', mexico_reported: 20, partner_reported: 21 }],
  seizures: [{ id: 1, date: '2026-12-01', substance: 'precursor chemicals', quantity: 200, unit: 'l', state: 'Sonora' }],
  notices: ['Source: UN Comtrade. Country-level customs statistics.'],
} // prettier-ignore

function renderAt(path: string) {
  const fetchMock = mockApi({
    '/health': { status: 'ok', version: '0', db: 'ok', postgis_version: '3.5', worker_last_heartbeat: null },
    '/llm/usage': { month: '2026-12-01', spent_usd: 1, cap_usd: 75, pause_threshold_usd: 60, paused: false, calls: 1, failed_calls: 0, quarantined: 0, by_stage: [] },
    '/precursors/codes': codes,
    '/precursors/trade': trade,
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
})
