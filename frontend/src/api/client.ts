import { toQuery } from '../lib/query'
import type {
  AcledStateTotals,
  AcledWeeklyMeta,
  AcledWeeklySeries,
  ActorSummary,
  Adjacency,
  AreaProps,
  Claim,
  ClaimList,
  ClusterDetail,
  CrimeChoropleth,
  CrimeMethodology,
  DesignationPage,
  LinkedGroup,
  TopicLabelInput,
  TopicLabelRecord,
  TopicReview,
  DocumentDetail,
  DocumentPage,
  EventDetail,
  EventPage,
  EventPoints,
  EventTypeCount,
  EventsMeta,
  FirearmTraces,
  StrategicCorridorNodes,
  StrategicDroneSupply,
  StrategicSiteCollection,
  Health,
  LLMUsage,
  LabelInput,
  LabelQueue,
  LabelRecord,
  MetricSeries,
  PrecursorAnalysis,
  PrecursorCode,
  PrecursorTrade,
  RoleTotals,
  RouteFamily,
  RouteIndicator,
  MonthCount,
  MunicipalityProps,
  NodeProps,
  MergeSuggestionList,
  PersonDetail,
  PersonPage,
  PersonSummary,
  ReferenceCollection,
  InfrastructureCategory,
  InfrastructureCollection,
  SavedPng,
  Snapshot,
  SnapshotSummary,
  SeizureSeries,
  SourceCount,
  ElectricitySummary,
  PatternCandidates,
  UxsSummary,
} from './types'

/** All API calls go through the Vite dev proxy at /api → 127.0.0.1:8000. */
export const API_BASE = '/api'

export class ApiError extends Error {
  readonly status: number | null

  constructor(message: string, status: number | null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, { headers: { Accept: 'application/json' }, ...init })
  } catch (err) {
    throw new ApiError(`API unreachable: ${(err as Error).message}`, null)
  }
  if (!res.ok) {
    const method = init?.method ?? 'GET'
    let detail = ''
    try {
      const body = (await res.json()) as { detail?: unknown }
      if (typeof body.detail === 'string') detail = `: ${body.detail}`
    } catch {
      // non-JSON error body
    }
    throw new ApiError(`${method} ${path} failed with HTTP ${res.status}${detail}`, res.status)
  }
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

function sendJson<T>(method: 'PUT' | 'POST' | 'DELETE', path: string, body?: unknown): Promise<T> {
  return getJson<T>(path, {
    method,
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
}

export type LabelTopic = 'grid' | 'uxs'

export const api = {
  health: (init?: RequestInit) => getJson<Health>('/health', init),
  aoi: (phase = 1, init?: RequestInit) =>
    getJson<ReferenceCollection<AreaProps>>(`/reference/aoi?phase=${phase}`, init),
  nodes: (init?: RequestInit) => getJson<ReferenceCollection<NodeProps>>('/reference/nodes', init),
  adjacency: (init?: RequestInit) => getJson<Adjacency[]>('/reference/adjacency', init),
  eventsMeta: (init?: RequestInit) => getJson<EventsMeta>('/events/meta', init),
  eventTypes: (init?: RequestInit) => getJson<EventTypeCount[]>('/events/types', init),
  eventPoints: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<EventPoints>(`/events/geojson${toQuery(params)}`, init),
  event: (id: number, init?: RequestInit) => getJson<EventDetail>(`/events/${id}`, init),
  events: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<EventPage>(`/events${toQuery(params)}`, init),
  priorityUxs: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<UxsSummary>(`/priority/uxs${toQuery(params)}`, init),
  priorityElectricity: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<ElectricitySummary>(`/priority/electricity${toQuery(params)}`, init),
  patternCandidates: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<PatternCandidates>(`/patterns/candidates${toQuery(params)}`, init),
  claims: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<ClaimList>(`/claims${toQuery(params)}`, init),
  disputeClaim: (id: number, body: { disputed: boolean; note?: string | null }) =>
    sendJson<Claim>('PUT', `/claims/${id}/dispute`, body),
  deleteClaim: (id: number) => sendJson<undefined>('DELETE', `/claims/${id}`),
  infrastructure: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<InfrastructureCollection>(`/reference/infrastructure${toQuery(params)}`, init),
  precursorCodes: (init?: RequestInit) => getJson<PrecursorCode[]>('/precursors/codes', init),
  precursorTrade: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<PrecursorTrade>(`/precursors/trade${toQuery(params)}`, init),
  precursorAnalysis: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<PrecursorAnalysis>(`/precursors/analysis${toQuery(params)}`, init),
  roleTotals: (role: string, params: Record<string, unknown>, init?: RequestInit) =>
    getJson<RoleTotals>(`/precursors/roles/${encodeURIComponent(role)}${toQuery(params)}`, init),
  routeFamilies: (init?: RequestInit) => getJson<RouteFamily[]>('/routes/families', init),
  firearmTraces: (init?: RequestInit) => getJson<FirearmTraces>('/firearms/traces', init),
  strategicSites: (init?: RequestInit) =>
    getJson<StrategicSiteCollection>('/strategic/sites', init),
  strategicCorridorNodes: (init?: RequestInit) =>
    getJson<StrategicCorridorNodes>('/strategic/corridor-nodes', init),
  strategicDroneSupply: (init?: RequestInit) =>
    getJson<StrategicDroneSupply>('/strategic/drone-supply', init),
  routeIndicator: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<RouteIndicator>(`/routes/indicators${toQuery(params)}`, init),
  infrastructureCategories: (init?: RequestInit) =>
    getJson<InfrastructureCategory[]>('/reference/infrastructure/categories', init),
  snapshots: (init?: RequestInit) => getJson<SnapshotSummary[]>('/snapshots', init),
  snapshot: (name: string, init?: RequestInit) =>
    getJson<Snapshot>(`/snapshots/${encodeURIComponent(name)}`, init),
  /** The saved PNG of a map snapshot or an analysis page (an <img> source). */
  snapshotPngUrl: (name: string, version?: string | null) =>
    `${API_BASE}/snapshots/${encodeURIComponent(name)}/png${version ? `?v=${encodeURIComponent(version)}` : ''}`,
  renderAnalysisPage: (name: string) =>
    getJson<SavedPng>(`/snapshots/${encodeURIComponent(name)}/render`, { method: 'POST' }),
  saveSnapshotPng: (name: string, png: Blob) =>
    getJson<SavedPng>(`/snapshots/${encodeURIComponent(name)}/png`, {
      method: 'PUT',
      headers: { Accept: 'application/json', 'Content-Type': 'image/png' },
      body: png,
    }),
  persons: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<PersonPage>(`/persons${toQuery(params)}`, init),
  person: (id: number, params: Record<string, unknown>, init?: RequestInit) =>
    getJson<PersonDetail>(`/persons/${id}${toQuery(params)}`, init),
  disputePerson: (id: number, body: { disputed: boolean; note?: string | null }) =>
    sendJson<PersonSummary>('PUT', `/persons/${id}/dispute`, body),
  mergeSuggestions: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<MergeSuggestionList>(`/persons/merge-suggestions${toQuery(params)}`, init),
  mergePersons: (body: { person_ids: number[]; primary_id: number }) =>
    sendJson<PersonSummary>('POST', '/persons/merges', body),
  undoMerge: (id: number) => sendJson<undefined>('POST', `/persons/merges/${id}/undo`),
  markDistinct: (body: { person_id: number; other_ids: number[] }) =>
    sendJson<undefined>('POST', '/persons/distinctions', body),
  clearDistinct: (id: number) => sendJson<undefined>('DELETE', `/persons/distinctions/${id}`),
  deletePerson: (id: number) => sendJson<undefined>('DELETE', `/persons/${id}`),
  dismissNamesake: (id: number) =>
    sendJson<PersonSummary>('DELETE', `/persons/${id}/namesake-review`),
  eventTimeseries: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<MonthCount[]>(`/events/timeseries${toQuery(params)}`, init),
  acledWeekly: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<AcledWeeklySeries>(`/acled/weekly${toQuery(params)}`, init),
  acledWeeklyMeta: (init?: RequestInit) => getJson<AcledWeeklyMeta>('/acled/weekly/meta', init),
  acledWeeklyStates: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<AcledStateTotals>(`/acled/weekly/states${toQuery(params)}`, init),
  actors: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<ActorSummary[]>(`/actors${toQuery(params)}`, init),
  borderMetrics: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<MetricSeries>(`/border/metrics${toQuery(params)}`, init),
  seizures: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<SeizureSeries>(`/seizures${toQuery(params)}`, init),

  // Phase 2
  municipalities: (init?: RequestInit) =>
    getJson<ReferenceCollection<MunicipalityProps>>('/reference/municipalities', init),
  documents: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<DocumentPage>(`/documents${toQuery(params)}`, init),
  documentSources: (init?: RequestInit) => getJson<SourceCount[]>('/documents/sources', init),
  document: (id: number, init?: RequestInit) => getJson<DocumentDetail>(`/documents/${id}`, init),
  cluster: (id: number, init?: RequestInit) => getJson<ClusterDetail>(`/clusters/${id}`, init),
  designations: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<DesignationPage>(`/designations${toQuery(params)}`, init),
  designationGroups: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<LinkedGroup[]>(`/designations/groups${toQuery(params)}`, init),
  crimeMeta: (init?: RequestInit) => getJson<CrimeMethodology[]>('/crime-incidence/meta', init),
  crime: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<CrimeChoropleth>(`/crime-incidence${toQuery(params)}`, init),
  llmUsage: (init?: RequestInit) => getJson<LLMUsage>('/llm/usage', init),
  labelQueue: (params: Record<string, unknown>, init?: RequestInit) =>
    getJson<LabelQueue>(`/labels/queue${toQuery(params)}`, init),
  putLabel: (body: LabelInput) => sendJson<LabelRecord>('PUT', '/labels', body),
  deleteLabel: (id: number) => sendJson<undefined>('DELETE', `/labels/${id}`),
  /** Topic label reviews: grid (ADR 0014) and UxS (ADR 0009 amendment 1). */
  topicReview: (topic: LabelTopic, params: Record<string, unknown>, init?: RequestInit) =>
    getJson<TopicReview>(`/${topic}/review${toQuery(params)}`, init),
  putTopicLabel: (topic: LabelTopic, body: TopicLabelInput) =>
    sendJson<TopicLabelRecord>('PUT', `/${topic}/labels`, body),
  deleteTopicLabel: (topic: LabelTopic, id: number) =>
    sendJson<undefined>('DELETE', `/${topic}/labels/${id}`),
}
