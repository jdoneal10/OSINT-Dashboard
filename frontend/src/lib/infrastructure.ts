/**
 * Infrastructure layer (ADR 0018): category colors and defaults. Points come from the owner's
 * PiX export (OpenStreetMap and NGA GeoNames); security-force positions are never stored.
 */

export const INFRA_COLORS: Record<string, string> = {
  'Electrical Power': '#facc15',
  'Oil and Gas': '#f97316',
  'Water and Waste': '#38bdf8',
  Transportation: '#a3a3a3',
  Maritime: '#2dd4bf',
  'Communication and Media': '#c084fc',
  'Military and Security': '#f87171',
  Political: '#60a5fa',
  Health: '#4ade80',
  Education: '#86efac',
  Commerce: '#fda4af',
  Agriculture: '#a3e635',
  'Religious and Cultural': '#d6d3d1',
  'Science and Research': '#93c5fd',
  Humanitarian: '#fb7185',
}
export const INFRA_OTHER_COLOR = '#e5e7eb'

/** Shown by default: grid, fuel, water, transport and maritime sites, plus prisons. */
export const INFRA_DEFAULT_CATEGORIES = [
  'Electrical Power',
  'Oil and Gas',
  'Water and Waste',
  'Transportation',
  'Maritime',
  'Communication and Media',
  'Military and Security',
]

/** Below this zoom the API sends only major sites (substations, plants, refineries...). */
export const INFRA_DENSE_ZOOM = 10

/** Display name: "Military and Security" now holds prisons only (rule 4 drops the rest). */
export const infraLabel = (category: string) =>
  category === 'Military and Security' ? 'Prisons' : category
