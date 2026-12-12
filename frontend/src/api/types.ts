import type { Geometry } from 'geojson'

export interface Citation {
  title: string
  publisher: string
  url: string
  accessed: string
  note?: string | null
}

export interface Health {
  status: 'ok' | 'degraded'
  version: string
  db: 'ok' | 'error'
  postgis_version: string | null
  worker_last_heartbeat: string | null
}

export interface ReferenceFeature<P> {
  type: 'Feature'
  id: string
  geometry: Geometry | null
  properties: P
}

export interface ReferenceCollection<P> {
  type: 'FeatureCollection'
  features: ReferenceFeature<P>[]
}

export interface AreaProps {
  slug: string
  name: string
  area_type: string
  country_iso3: string
  admin1_code: string | null
  phase: number
  label_point: [number, number]
  sources: Citation[]
}

export interface NodeProps {
  slug: string
  name: string
  node_type: string
  code: string | null
  country_iso3: string | null
  admin1_code: string | null
  label_point: [number, number] | null
  attributes: Record<string, unknown>
  sources: Citation[]
}

// ---------------------------------------------------------------- Phase 1

export interface EventActor {
  id: number
  name: string
  type: string
  role: 'actor1' | 'actor2' | 'assoc_actor1' | 'assoc_actor2' | 'perpetrator' | 'target' | string
}

export interface EventDetail {
  id: number
  source: string
  source_key: string
  source_url: string | null
  retrieved_at: string
  confidence: number | null
  event_date: string
  event_type: string
  sub_event_type: string | null
  fatalities: number | null
  lon: number | null
  lat: number | null
  geo_precision: number | null
  time_precision: number | null
  admin1_code: string | null
  admin1_name: string | null
  admin2_name: string | null
  location_name: string | null
  description: string | null
  credibility: number | null
  cluster_id: number | null
  in_aoi: boolean
  /** Priority border-threat category (ADR 0007), or null. */
  border_threat: string | null
  /** Unmanned systems (extract-v7; ADR 0009): set when the event involves criminal UxS. */
  uxs_activity?: string | null
  uxs_platform?: string | null
  uxs_missions?: string[]
  uxs_payloads?: string[]
  /** Ladder rungs 6-8 the source reports (extract-v13, uxs-v5; ADR 0009 amendment 2). */
  uxs_capabilities?: string[]
  /** Diffusion-carrier evidence the source reports (extract-v14, uxs-v6; ADR 0016 F8). */
  uxs_carriers?: string[]
  /** Reported electricity theft (extract-v7): method, what it powered, facilitator role. */
  energy_method?: string | null
  energy_powered?: string[]
  energy_facilitator?: string | null
  /** Scale exactly as the source reports it (kW, MW, equipment count); never estimated. */
  energy_scale?: string | null
  /** Criminal interaction with the grid (ADR 0014): one kind, or null. */
  grid_interaction?: string | null
  /** Reported facts that suggest electricity theft without claiming it (ADR 0014). */
  energy_indicators?: string[]
  /** Supporting quote from the source text (news-derived events only). */
  evidence: string | null
  actors: EventActor[]
  /** Documents the event was extracted from (empty for ACLED). */
  document_ids: number[]
}

/** Compact map-point properties from /events/geojson. */
export interface EventPointProps {
  id: number
  d: string
  t: string
  f: number
  gp: number | null
  a: number[]
  bt: string | null
}

export interface EventPoints {
  type: 'FeatureCollection'
  features: { type: 'Feature'; id: number; geometry: GeoJSON.Point; properties: EventPointProps }[]
  truncated: boolean
}

export interface EventsMeta {
  total: number
  min_date: string | null
  max_date: string | null
  accessed: string | null
  sources: string[]
}

export interface EventTypeCount {
  event_type: string
  events: number
}

/** Combined weekly ACLED series (ADR 0011): events up to the horizon, aggregates after. */
export type AcledOrigin = 'events' | 'aggregate'

export interface AcledWeeklyMeta {
  events_through: string | null
  horizon_week_end: string | null
  aggregate_snapshot: string | null
  aggregate_first_week: string | null
  aggregate_last_week: string | null
  events_accessed: string | null
  aggregate_accessed: string | null
}

export interface AcledWeekPoint {
  week: string
  events: number
  fatalities: number
  origin: AcledOrigin
}

export interface AcledWeeklySeries {
  meta: AcledWeeklyMeta
  points: AcledWeekPoint[]
}

export interface AcledStateTotals {
  meta: AcledWeeklyMeta
  start: string | null
  end: string | null
  origins: AcledOrigin[]
  items: { admin1_code: string; events: number; fatalities: number }[]
}

export interface MonthCount {
  month: string
  admin1_code: string | null
  events: number
  fatalities: number
}

export interface ActorSummary {
  id: number
  slug: string
  name: string
  actor_type: string
  parent_id: number | null
  aliases: string[]
  event_count: number
  designation_count: number
}

export interface SeriesPoint {
  month: string
  group: string | null
  value: number
}

export interface MetricSeries {
  metric: string
  aor: string[]
  unit: string | null
  group_by: string | null
  as_of: string | null
  snapshots: string[]
  retrieved_at: string | null
  notice: string
  series: SeriesPoint[]
}

export interface SeizureSeries {
  aor: string[]
  weight: MetricSeries
  events: MetricSeries
}

export interface Adjacency {
  sector: string
  name: string
  adjacent_admin1: string[]
  field_office: string | null
  method: string | null
  sources: Citation[]
}

// ---------------------------------------------------------------- Phase 2

export interface SourceRef {
  slug: string
  name: string
  reliability: string
}

export interface SourceCount extends SourceRef {
  documents: number
}

export interface ClusterRef {
  id: number
  reliability: string | null
  credibility: number | null
  /** Admiralty grade, e.g. "B2". */
  admiralty: string | null
  n_documents: number
  n_independent_sources: number
  has_conflicts: boolean
  /** An ACLED event is attached as corroboration (ADR 0006); show ACLED attribution. */
  acled_corroborated: boolean
}

export type PipelineStatus =
  'new' | 'filtered_out' | 'relevant' | 'batched' | 'extracted' | 'quarantined' | 'skipped'

export interface DocumentSummary {
  id: number
  title: string | null
  summary_en: string | null
  source: SourceRef
  url: string | null
  published_at: string | null
  retrieved_at: string
  language: string | null
  status: PipelineStatus
  relevance_score: number | null
  duplicate_of_id: number | null
  n_events: number
  n_seizures: number
  in_aoi: boolean
  /** Border-threat categories of the document's events (ADR 0007). */
  border_threats: string[]
  clusters: ClusterRef[]
  admiralty: string | null
}

export interface DocumentPage {
  items: DocumentSummary[]
  next_cursor: string | null
}

export interface SeizureRecord {
  id: number
  source: string
  seizure_date: string
  substance: string
  chemical_class: string | null
  quantity: number | null
  unit: string | null
  seizing_agency: string | null
  admin1_code: string | null
  node_id: number | null
  lon: number | null
  lat: number | null
  in_aoi: boolean
  /** Small drug amount or contraband (owner priority framework); hidden from the feed by default. */
  low_priority: boolean
  /** How traffickers moved and hid the item, as reported (extract-v16 rule S7); null: not stated. */
  conveyance?: string | null
  concealment?: string | null
  /** Cash and monetary instruments only: ISO 4217 code (extract-v17, v18). */
  currency?: string | null
  confidence: number | null
  credibility: number | null
  llm_model: string | null
  /** The record standing for this seizure when other documents report it too (ADR 0017). */
  duplicate_of_id?: number | null
  /** Documents reporting this seizure (1 when only this one does). */
  reports?: number
  prompt_version: string | null
}

export interface QuarantineEntry {
  id: number
  stage: string
  model: string
  prompt_version: string
  reason: string
  error: string | null
  created_at: string
}

export type Verdict = 'correct' | 'incorrect' | 'partial'
export type LabelTarget = 'events' | 'seizures' | 'documents' | 'persons'

export interface LabelRecord {
  id: number
  document_id: number
  target_table: LabelTarget
  target_id: number
  field: string
  verdict: Verdict
  note: string | null
  prompt_version: string | null
  /** Relevance labels: the pipeline decision judged, frozen at labeling time. */
  judged_decision: 'relevant' | 'not_relevant' | null
  updated_at: string
}

export interface LabelInput {
  document_id: number
  target_table: LabelTarget
  target_id: number
  field: string
  verdict: Verdict
  note?: string | null
}

export interface DocumentDetail extends DocumentSummary {
  original_text: string | null
  feed_summary: string | null
  text_policy: string
  relevance_model: string | null
  llm_model: string | null
  prompt_version: string | null
  llm_input_tokens: number | null
  llm_output_tokens: number | null
  events: EventDetail[]
  seizures: SeizureRecord[]
  /** Persons extracted from this document, with this document's claims only (ADR 0013). */
  persons?: DocPerson[]
  quarantine: QuarantineEntry[]
  labels: LabelRecord[]
  duplicates: number[]
}

export interface Assessment {
  id: number
  judgment: string
  likelihood: string | null
  analytic_confidence: string | null
  resolved: Record<string, unknown>
  cited_document_ids: number[]
  cited_event_ids: number[]
  llm_model: string | null
  prompt_version: string | null
  created_at: string
}

export interface ClusterDetail extends ClusterRef {
  first_date: string
  last_date: string
  event_type: string
  admin1_code: string | null
  lon: number | null
  lat: number | null
  n_events: number
  confidence: number | null
  conflicts: Record<string, unknown[]>
  events: EventDetail[]
  documents: DocumentSummary[]
  assessments: Assessment[]
}

export interface DesignationRecord {
  id: number
  source: string
  source_url: string | null
  retrieved_at: string
  designation_type: string
  program: string | null
  action: string
  action_date: string
  title: string
  listed_parties: { name: string; type: string; aliases?: string[] }[]
  linked_to: LinkedParty[]
  actors: { id: number; name: string; basis: 'named' | 'linked' | 'linked_via' }[]
}

/** A party OFAC says a listing is linked to (ADR 0021). A null name is withheld. */
export interface LinkedParty {
  name: string | null
  type: string
  source_url: string | null
  us_person: boolean
  linked_to: LinkedParty[]
}

export interface LinkedGroup {
  id: number
  name: string
  named: number
  linked: number
  linked_via: number
}

export interface DesignationPage {
  items: DesignationRecord[]
  total: number
}

export interface CrimeMethodology {
  methodology: string
  snapshot_date: string
  first_month: string
  last_month: string
  crime_types: string[]
}

export interface CrimeChoropleth {
  methodology: string
  snapshot_date: string
  crime_type: string
  start: string
  end: string
  items: { admin2_code: string; admin1_code: string; name: string | null; value: number }[]
}

export interface MunicipalityProps {
  code: string
  name: string
  admin1_code: string
}

export interface LLMUsage {
  month: string
  spent_usd: number
  cap_usd: number
  pause_threshold_usd: number
  paused: boolean
  calls: number
  failed_calls: number
  quarantined: number
  by_stage: { stage: string; model: string; calls: number; cost_usd: number }[]
}

export interface LabelQueueItem {
  document_id: number
  source: string
  status: PipelineStatus
  title: string | null
  n_records: number
  n_labeled_records: number
  relevance_labeled: boolean
  done: boolean
  /** Appended so enough documents with records get labeled (record_documents). */
  top_up?: boolean
}

export interface LabelQueue {
  size: number
  done: number
  items: LabelQueueItem[]
}

/** /priority/* panels (ADR 0009): counts of reported events. */
export interface TopicMonth {
  month: string // 'YYYY-MM'
  counts: Record<string, number>
}

export interface TopicSummary {
  total: number
  sources: number
  /** ACLED-derived events in the view (the ACLED passes); the view then carries attribution. */
  acled_events: number
  months: TopicMonth[]
  breakdown: Record<string, Record<string, number>>
  states: Record<string, number>
  caveat: string
}

export interface LadderRow {
  rung: number
  label: string
  /** False when no extraction field can show this rung yet. */
  captured: boolean
  use: number
  capability: number
  first_seen: string | null
  last_seen: string | null
}

export interface UxsSummary extends TopicSummary {
  ladder: LadderRow[]
  ladder_note: string
}

/** /patterns/candidates (ADR 0015, IR 7): detector output for the owner's review, never findings. */
export type PatternKind = 'first' | 'first_in_state' | 'share_shift' | 'emerging_term'

export interface PatternEvidence {
  records: number
  acled_records?: number
  independent_sources: number
  outlets?: string[]
  places: number
  dates: number
  first_seen: string
  last_seen: string
  event_ids: number[]
  document_ids: number[]
  recent_share?: number
  baseline_share?: number
  corpus?: 'news' | 'acled'
}

export interface PatternCandidate {
  id: number
  topic: 'uxs' | 'energy'
  kind: PatternKind
  key: string
  scope: string
  label: string
  score: number
  evidence: PatternEvidence
  as_of: string
  active: boolean
  status: 'new' | 'watch' | 'dismissed' | 'promoted'
  first_detected_at: string
  last_detected_at: string
}

/** A claim about how drone capability spreads, as one source reports it (ADR 0016 §4). */
export interface Claim {
  id: number
  document_id: number
  document_title: string | null
  source: string
  source_url: string | null
  reported_on: string
  summary: string
  mechanism: string
  claim_type: string
  /** A role or institution, never a person. */
  claimant: string
  cited_origin: string | null
  specificity: string
  organization: string | null
  evidence: string | null
  reliability: string
  credibility: number
  status: 'reported' | 'disputed'
  dispute_note: string | null
  prompt_version: string | null
}

export interface ClaimList {
  total: number
  mechanisms: Record<string, number>
  items: Claim[]
  caveat: string
}

export interface PatternCandidates {
  items: PatternCandidate[]
  as_of: string | null
  /** Candidates resting on ACLED records: the view then carries ACLED attribution. */
  acled_events: number
  /** topic -> corpus -> how many older records layer 2 has, and how many it needs. */
  term_baselines: Record<
    string,
    Record<string, { baseline: number; recent: number; needed: number }>
  >
  caveat: string
  thresholds: string
}

/** /priority/electricity (ADR 0014): each layer counted on its own, never merged. */
export interface ElectricitySummary {
  /** Layer 1: reported grid interactions, theft as one kind. */
  reported: TopicSummary
  /** Layer 2: indicator, not a theft claim. */
  indicators: TopicSummary
  indicator_note: string
}

export interface EventPage {
  items: EventDetail[]
  next_cursor: string | null
}

/** Person records (hard rule 3; ADR 0008, ADR 0013): every claim cited and graded. */
export interface PersonSummary {
  id: number
  display_name: string
  roles: string[]
  organizations: string[]
  /** Distinct outlets; outlets may reprint one another. */
  n_sources: number
  n_documents: number
  n_records: number
  last_reported_on: string | null
  us_person: boolean
  disputed: boolean
  /** Documents whose U.S.-person report matches this record's full name only: is it a
   * namesake? The owner decides (ADR 0013 amendment 3). */
  namesake_review?: number[]
}

export interface PersonPage {
  items: PersonSummary[]
  total: number
}

export interface PersonCitation {
  source: string
  source_url: string | null
  document_id: number | null
  designation_id: number | null
  reported_on: string
  /** Admiralty reliability + credibility, e.g. "B3". */
  grade: string
  evidence: string | null
  basis: string // always "as reported"
}

export interface PersonClaim {
  kind: 'role' | 'alias' | 'nationality' | 'status' | 'title' | 'organization' | 'event'
  value: string
  record_id: number
  /** The name this claim's source published. */
  reported_name: string
  actor_id: number | null
  event_id: number | null
  event_date: string | null
  citation: PersonCitation
}

export interface PersonRecord {
  id: number
  display_name: string
  sources: string[]
  us_person: boolean
  /** Undo this to separate the record; null on the record whose name is shown. */
  merge_id: number | null
  into_id: number | null
  /** Who linked it: the owner, the automatic pass (ADR 0013 amendment 3) or a relink. */
  merged_by: 'owner' | 'auto' | 'relink' | null
  confidence: 'high' | 'moderate' | null
  /** What the records share, for an automatic merge. */
  criteria: string[]
  matched_with: number | null
}

export interface PersonDetail extends PersonSummary {
  dispute_note: string | null
  claims: PersonClaim[]
  records: PersonRecord[]
  distinct_from: { id: number; person_id: number; display_name: string }[]
}

export interface MergeSuggestion {
  primary_id: number
  us_person: boolean
  candidates: {
    person: PersonSummary
    sources: string[]
    aliases: string[]
    evidence: string | null
    selected: boolean
    reasons: string[]
    warning: string | null
  }[]
}

export interface MergeSuggestionList {
  items: MergeSuggestion[]
  hidden_us_persons: number
}

export interface DocPersonClaim {
  evidence?: string | null
  kind: string
  value: string
  event_id: number | null
}

export interface DocPerson {
  id: number
  display_name: string
  us_person: boolean
  disputed: boolean
  claims: DocPersonClaim[]
}

/**
 * Owner label on one event's topic verdict: grid (ADR 0014 step 6) or UxS (ADR 0009
 * amendment 1); ACLED or news. The fields the labeling page uses.
 */
export interface TopicLabelRecord {
  id: number
  event_id: number
  verdict: Verdict
  /** Partly wrong: the items that are wrong. */
  wrong: string[]
  prompt_version: string | null
  note: string | null
  updated_at: string
}

/** Grid label; the verdict judged is frozen when the label is saved. */
export interface GridLabelRecord extends TopicLabelRecord {
  judged_kind: string | null
  judged_indicators: string[]
}

/** UxS label; the verdict judged is frozen when the label is saved. */
export interface UxsLabelRecord extends TopicLabelRecord {
  judged_activity: string
  judged_platform: string
  judged_missions: string[]
  judged_payloads: string[]
  judged_capabilities: string[]
  judged_carriers: string[]
}

export interface TopicLabelInput {
  event_id: number
  verdict: Verdict
  wrong: string[]
  note?: string | null
}
export type GridLabelInput = TopicLabelInput

/** One event in a topic review (grid or UxS). */
export interface TopicReviewItem {
  event_id: number
  source: string
  source_key: string
  event_date: string
  event_type: string
  sub_event_type: string | null
  admin1_name: string | null
  admin2_name: string | null
  description: string | null
  actors: string[]
  evidence: string | null
  prompt_version: string | null
  document_ids: number[]
  /** The group the review interleaves by (grid: kind or first indicator; UxS: activity). */
  stratum: string
  label: TopicLabelRecord | null
  /** Reclassified since it was labeled: the label judged another verdict. */
  stale: boolean
}

export interface GridReviewItem extends TopicReviewItem {
  kind: string | null
  indicators: string[]
  label: GridLabelRecord | null
}

export interface UxsReviewItem extends TopicReviewItem {
  activity: string
  platform: string
  missions: string[]
  payloads: string[]
  capabilities: string[]
  carriers: string[]
  label: UxsLabelRecord | null
}

export interface TopicReview<T extends TopicReviewItem = TopicReviewItem> {
  size: number
  /** Current labels only; a stale label is to do again. */
  labeled: number
  strata: Record<string, number>
  items: T[]
}
export type GridReview = TopicReview<GridReviewItem>
export type UxsReview = TopicReview<UxsReviewItem>

/** Annotated map snapshots (``/snapshots``): chosen records with the owner's analytic text. */
export type SnapshotColor =
  'blue' | 'orange' | 'aqua' | 'yellow' | 'magenta' | 'green' | 'violet' | 'red'
export type LonLat = [number, number]

export interface SnapshotCategory {
  key: string
  label: string
  color: SnapshotColor
}

export interface SnapshotItem {
  n: number
  category: string
  text: string
  record: { kind: 'event' | 'seizure' | 'cluster'; id: number } | null
  at: LonLat | null
  /** Degrees from the point to its numbered badge. */
  badge: [number, number]
  lon: number
  lat: number
  /** Located only to the state: drawn hollow. */
  state_level: boolean
  source: string | null
}

export interface SnapshotSpec {
  title: string
  subtitle: string
  bounds: [LonLat, LonLat]
  categories: SnapshotCategory[]
  areas: { category: string; center: LonLat; radius: [number, number]; angle: number }[]
  arrows: { category: string; start: LonLat; end: LonLat; curve: number; dashed: boolean }[]
  labels: { text: string; at: LonLat; category: string | null }[]
  judgments: string[]
  notes: string
}

export interface Snapshot {
  name: string
  spec: SnapshotSpec
  items: SnapshotItem[]
  sources: string[]
  /** Any ACLED record: the sheet carries ACLED's attribution. */
  acled: boolean
  png_saved_at: string | null
}

export interface SnapshotSummary {
  name: string
  title: string
  /** "map": a map snapshot spec; "analysis": a page with no map (scorecard and charts). */
  kind: 'map' | 'analysis'
  modified: string
  png_saved_at: string | null
}

export interface SavedPng {
  path: string
  bytes: number
}

/** Infrastructure layer (``/reference/infrastructure``; ADR 0018). */
export interface InfrastructureProps {
  id: number
  name: string | null
  feature: string
  subtype: string
  category: string
  major: boolean
  origin: string
  source_url: string | null
}

export interface InfrastructureCollection {
  type: 'FeatureCollection'
  features: {
    type: 'Feature'
    id: string
    geometry: GeoJSON.Point
    properties: InfrastructureProps
  }[]
  truncated: boolean
  attribution: string
}

export interface InfrastructureCategory {
  category: string
  sites: number
  major: number
}

// ---------------------------------------------------------------- Phase 4: precursors (ADR 0019)

export interface WatchlistItemOut {
  slug: string
  name: string
  role: string
  ir: number
  cas_number: string | null
  control_status: string | null
  notes: string | null
  sources: { title: string; publisher: string; url: string; accessed: string; note?: string }[]
}

export interface PrecursorCode {
  hs_code: string
  hs_specific: boolean
  roles: string[]
  items: WatchlistItemOut[]
  mexico_reports: boolean
  mirror_reports: string[]
  mirror_gap: boolean
  last_period: string | null
  mexico_last_12m_usd: number | null
}

export interface TradeSeries {
  name: string
  values: (number | null)[]
}

/** A cited policy event marked on the trade charts (data/reference/trade_events.yaml). */
export interface TradeEvent {
  slug: string
  date: string
  country: string
  title: string
  summary: string
  sources: { title: string; publisher: string; url: string }[]
}

/** Mexico-reported imports from a partner against the partner's reported exports (USD). */
export interface MirrorGap {
  year: number
  partner: string
  mexico_reported: number
  partner_reported: number
  ratio: number | null
  flag: boolean
}

export interface PrecursorAnalysis {
  hs_code: string
  origin: {
    measure: 'usd' | 'kg'
    quarters: string[]
    shares: TradeSeries[]
    tested: string[]
    changes: { partner: string; quarter: string; before: number; after: number }[]
    displacements: {
      partner: string
      quarter: string
      drop: number
      gains: { partner: string; rise: number }[]
    }[]
  }
  mirror: MirrorGap[]
  unit_values: {
    median_usd_per_kg: number | null
    rows: number
    years: number[]
    yearly: TradeSeries[]
    outliers: {
      period: string
      partner: string
      kg: number
      usd: number
      usd_per_kg: number
      z: number
    }[]
  }
  events: TradeEvent[]
  notices: string[]
}

export interface RoleTotals {
  role: string
  ir: number
  measure: 'usd' | 'kg'
  unit: string
  codes: string[]
  years: number[]
  partial_years: number[]
  imports_by_partner: TradeSeries[]
  by_code: { hs_code: string; names: string[]; total: number }[]
  mirror: MirrorGap[]
  events: TradeEvent[]
  notices: string[]
}

export interface PrecursorTrade {
  hs_code: string
  measure: 'usd' | 'kg'
  unit: string
  periods: string[]
  imports_by_partner: TradeSeries[]
  mexico_total: TradeSeries
  mirror: TradeSeries[]
  events: TradeEvent[]
  seizures: {
    id: number
    date: string
    substance: string
    quantity: number | null
    unit: string | null
    state: string | null
  }[]
  notices: string[]
}

// ---------------------------------------------------------------- Phase 4: route indicators (decision 21)

export interface RouteFamily {
  slug: string
  label: string
  unit: string
  groups: string[]
  group_names: Record<string, string>
}

export interface RouteIndicator {
  family: RouteFamily
  group: string
  months: string[]
  totals: number[]
  nodes: {
    slug: string
    name: string
    tested: boolean
    shares: (number | null)[]
    weight_shares: (number | null)[] | null
  }[]
  changes: { node: string; month: string; before: number; after: number; delta: number }[]
  displacements: { node: string; month: string; drop: number; gains: [string, number][] }[]
  method: string
  notices: string[]
}

/** ATF trace counts for firearms recovered in Mexico, newest edition (ADR 0019 part 4). */
export interface FirearmTraces {
  title: string
  as_of: string
  url: string | null
  editions: string[]
  years: number[]
  totals: number[]
  us_sourced_share: number[]
  source: { category: string; label: string; values: number[] }[]
  types: { category: string; label: string; values: number[] }[]
  previous: { as_of: string; totals: Record<string, number> } | null
  caveats: string[]
  attribution: string
}

/** A state-linked site from the PiX strategic-competition compilation (ADR 0011): context for
 * the TCO views, never TCO activity. */
export interface StrategicSite {
  id: number
  name: string
  actor_name: string
  actor_nation: string
  actor_type: string | null
  category: string
  subcategory: string | null
  status: string | null
  city: string | null
  location_precision: string | null
  source_title: string | null
  source_url: string | null
  n_sources: number
}

export interface StrategicSiteCollection {
  type: 'FeatureCollection'
  features: {
    type: 'Feature'
    id: string
    geometry: GeoJSON.Point
    properties: StrategicSite & { drone_supply: boolean }
  }[]
  attribution: string
  notice: string
}

export interface StrategicCorridorNodes {
  radius_km: number
  nodes: {
    slug: string
    name: string
    node_type: string
    sites: (StrategicSite & { distance_km: number })[]
  }[]
  attribution: string
  notice: string
}

export interface StrategicDroneSupply {
  states: { admin1_code: string; state: string; sites: StrategicSite[]; drone_events: number }[]
  unplaced: number
  events_note: string
  attribution: string
  notice: string
}
