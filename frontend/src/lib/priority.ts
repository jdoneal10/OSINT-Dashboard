/**
 * Display labels for the priority-topic categories (owner framework,
 * docs/framework/uxs-and-electricity-theft.md; ADR 0009). The categories are owner judgment;
 * what a record carries is what its source reported.
 */
export const CATEGORY_LABELS: Record<string, string> = {
  // UxS activity
  employment: 'Use',
  recovery_or_seizure: 'Recovery or seizure',
  procurement_or_import: 'Procurement or import',
  assembly_or_modification: 'Assembly or modification',
  training: 'Training',
  prosecution: 'Prosecution',
  // UxS platform
  suas_multirotor: 'Small multirotor',
  fpv: 'FPV',
  fixed_wing: 'Fixed wing',
  heavy_lift_or_hybrid: 'Heavy lift or hybrid',
  ugv: 'Ground robot (UGV)',
  usv: 'Uncrewed boat (USV)',
  unknown: 'Unknown',
  // UxS mission
  surveillance: 'Surveillance',
  route_security: 'Route security',
  overwatch: 'Overwatch',
  attack: 'Attack',
  logistics: 'Logistics',
  coercion_or_propaganda: 'Coercion or propaganda',
  surveillance_of_security_forces: 'Surveillance of security forces',
  monitoring_economic_activity: 'Monitoring economic activity',
  // UxS payload
  explosive_or_grenade: 'Explosive or grenade',
  ied: 'IED',
  camera_or_thermal: 'Camera or thermal',
  release_mechanism: 'Release mechanism',
  supply: 'Supply',
  loudspeaker_or_light: 'Loudspeaker or light',
  // Ladder rungs 6-8 a source reports (ADR 0009 amendment 2)
  coordinated_multi_uxs: 'Coordinated multi-UxS operation',
  relay_or_repeater: 'Relay or repeater',
  // Diffusion-carrier evidence (ADR 0016 F8; IR 8 PIRs 3-5)
  procurement_or_components: 'Procurement or components',
  foreign_training: 'Foreign training',
  veteran_or_ex_military: 'Veteran or ex-military',
  alliance_transfer: 'Alliance transfer',
  online_footage_or_tutorial: 'Online footage or tutorial',
  sale_regulation: 'Sale regulation',
  // Claim mechanisms and types (ADR 0016 §4)
  commercial_procurement: 'Commercial procurement',
  online_diffusion: 'Online diffusion',
  independent_development: 'Independent development',
  allegation: 'Allegation',
  official_statement: 'Official statement',
  seizure_based_inference: 'Inference from a seizure',
  expert_assessment: 'Expert assessment',
  autonomy: 'Autonomy',
  none_reported: 'None reported',
  // Electricity theft
  meter_bypass: 'Meter bypass',
  illegal_line_connection: 'Illegal line connection',
  transformer_or_feeder_tampering: 'Transformer or feeder tampering',
  insider_facilitation: 'Insider facilitation',
  crypto_mining: 'Crypto mining',
  cultivation: 'Cultivation',
  drug_lab: 'Drug lab',
  warehouse_or_storage: 'Warehouse or storage',
  refrigeration: 'Refrigeration',
  communications: 'Communications',
  residential_compound: 'Residential compound',
  other: 'Other',
  utility_employee: 'Utility employee',
  contractor: 'Contractor',
  electrician: 'Electrician',
  official: 'Official',
  property_manager: 'Property manager',
  // Grid interactions (ADR 0014)
  theft: 'Electricity theft',
  deliberate_outage_or_sabotage: 'Deliberate outage or sabotage',
  attack_on_utility_workers: 'Attack on utility workers',
  extortion_or_service_control: 'Extortion or service control',
  infrastructure_theft: 'Infrastructure theft',
  utility_withdrawal: 'Utility withdrawal',
  // Energy indicators (ADR 0014): suggest theft without claiming it
  mining_equipment_seized: 'Mining equipment seized',
  high_load_site: 'High-load site',
  outage_in_contested_area: 'Outage in contested area',
  utility_insider_reported: 'Utility insider reported',
  fuel_theft: 'Fuel theft',
}

/** Grid-interaction kinds and energy indicators, in the owner framework's order. */
export const GRID_KINDS = [
  'theft',
  'deliberate_outage_or_sabotage',
  'attack_on_utility_workers',
  'extortion_or_service_control',
  'infrastructure_theft',
  'utility_withdrawal',
]
export const ENERGY_INDICATORS = [
  'mining_equipment_seized',
  'high_load_site',
  'outage_in_contested_area',
  'utility_insider_reported',
  'fuel_theft',
]

export const categoryLabel = (key: string): string =>
  CATEGORY_LABELS[key] ?? key.replaceAll('_', ' ')

export type Topic = 'uxs' | 'energy_theft'

/** Event-list topic filters: the priority topics and ADR 0014's electricity layers. */
export type EventTopic = Topic | 'grid' | 'energy_indicator'

/** Electricity panel tabs (ADR 0014): reported, indicators, assessments; never merged. */
export type ElectricityLayer = 'reported' | 'indicators' | 'assessments'

export interface Period {
  key: string
  label: string
  days: number | null
}

export const PERIODS: Period[] = [
  { key: '90d', label: 'Last 90 days', days: 90 },
  { key: '1y', label: 'Last 12 months', days: 365 },
  { key: 'all', label: 'All reporting', days: null },
]

/** ISO start date for a period, or undefined for all reporting. */
export function periodStart(p: Period, today = new Date()): string | undefined {
  if (p.days === null) return undefined
  const d = new Date(today)
  d.setDate(d.getDate() - p.days)
  return d.toISOString().slice(0, 10)
}
