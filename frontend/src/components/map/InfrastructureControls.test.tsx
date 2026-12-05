import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import LayerPanel from '../LayerPanel'
import type { LayerVisibility } from './OperationalMap'
import InfrastructureControls from './InfrastructureControls'

const visibility: LayerVisibility = {
  aoi: true,
  poe: true,
  events: true,
  crime: false,
  acledStates: false,
  infrastructure: true,
}
const categories = [
  { category: 'Electrical Power', sites: 304195, major: 3549 },
  { category: 'Military and Security', sites: 167, major: 167 },
]

describe('Infrastructure layer', () => {
  it('toggles from the layer panel and filters by category, with prisons named as such', () => {
    const onToggle = vi.fn()
    const onChange = vi.fn()
    render(
      <LayerPanel
        basemap
        visibility={visibility}
        onToggle={onToggle}
        infrastructureControls={
          <InfrastructureControls
            categories={categories}
            selected={['Electrical Power']}
            onChange={onChange}
            zoom={6}
            shown={3549}
            truncated={false}
            loading={false}
            error={null}
          />
        }
      />,
    )
    fireEvent.click(screen.getByRole('checkbox', { name: /Infrastructure \(OSM, NGA\)/ }))
    expect(onToggle).toHaveBeenCalledWith('infrastructure')
    expect(screen.getByText('Prisons')).toBeInTheDocument()
    expect(screen.getByText(/Major sites only; zoom in past 10/)).toBeInTheDocument()
    expect(screen.getByText(/Security-force positions are never stored/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('checkbox', { name: /Prisons/ }))
    expect(onChange).toHaveBeenCalledWith(['Electrical Power', 'Military and Security'])
  })
})
