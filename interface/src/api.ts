export type Data = Record<string, unknown>
export type Geometry = { cell: number[][]; positions: number[][] }
export type Material = Geometry & {
  id: string
  name: string
  symbols: string[]
  fractional: number[][]
  formula: string
  composition: Record<string, number>
  volume: number
  density: number
  space_group: string
  space_group_number: number
  crystal_system: string
  source: string
  source_id: string
  version: string
  reference: Data
  parent_id: string | null
  kind: 'reference' | 'generated' | 'relaxed' | 'imported'
  created: string
  equivalent_atoms?: number[]
  wyckoffs?: string[]
  angles?: number[]
  lengths?: number[]
  symmetry_tolerance?: number
}
export type Frame = Geometry & {
  energy: number
  forces: number[][]
  stress: number[][]
  fmax: number
  step: number
}
export type Result = {
  id: string
  name: string
  material_id: string
  relaxed_id: string | null
  status: string
  reason?: string
  formula?: string
  conservative_bulk?: number
  density?: number
  bulk_modulus?: number
  energy_per_atom?: number
  fmax?: number
  score?: number
  pareto: boolean
  meets: boolean
  application?: { status: 'hold' | 'control' | 'review'; reasons: string[] }
  novelty?: string
  validation?: string
  verification_status?: string
  independent_bulk?: number
  disagreement?: number
  corroborated?: boolean
  matches?: string[]
  phase?: Data
  uncertainty?: number
  elapsed?: number
  step?: number
}
export type Detail = Result & {
  frames: Frame[]
  eos:
    | ({
        status: string
        volumes: number[]
        energies: number[]
        bulk_modulus: number | null
        volume0: number
        rmse: number
        sensitivity_gpa: number
      } & Data)
    | null
  warnings: string[]
  followups?: { method: string; summary: string; bulk?: number; bulk_difference_pct?: number }[]
  elastic?: Data
  verification?: Data
  calculator: Data
}
export type Settings = {
  calculator: string
  device: string
  steps: number
  fmax: number
  stress_tol: number
  variable_cell: boolean
  optimizer: string
  fixed: number[]
  eos: boolean
  elastic: boolean
  relax_ions: boolean
}
export type Config = {
  name: string
  question: string
  hypothesis: string
  elements: string[]
  exclude: string[]
  policy: string
  seed: number
  budget: number
  max_atoms: number
  minutes: number
  memory_gb: number
  density_max: number
  bulk_min: number
  density_weight: number
  uncertainty_penalty: number
  verify: boolean
  priority: number
  prototypes: string[]
  stop_after_hits: number | null
  stage: string
  learn_from: string | null
  reuse_cache: boolean
  settings: Settings
  material_ids: string[]
}
export type Campaign = {
  id: string
  reproduction_of?: string
  config: Config
  seconds?: number
  peak_rss?: number
  status: string
  created: string
  updated: string
  results: Result[]
  events: { time: string; message: string }[]
  summary: Data
}
export type Phase = {
  elements: string[]
  points: {
    formula: string
    fractions: number[]
    energy_per_atom: number
    formation_energy: number
    above_hull: number
    stable: boolean
    id: string
    products?: { formula: string; atom_fraction: number }[]
  }[]
  edges: [number, number][]
  method: string
  coverage: string
}
export type System = {
  cpu_percent: number
  memory_percent: number
  memory_gb: number
  available_gb: number
  workers: Data[]
  model: string
  mps: boolean
  platform: string
}
export type Policy = {
  id: string
  config?: Config
  campaign_id: string
  policy: string
  decision: string
  previous_id: string
  created: string
  metrics: Data
}
export type Reports = { reports: { name: string; url: string }[] }
export async function api<T>(path: string, body?: Data | FormData): Promise<T> {
  const res = await fetch(
    '/api/' + path,
    body instanceof FormData
      ? { method: 'POST', body }
      : body
        ? {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
          }
        : { cache: 'no-store' },
  )
  if (!res.ok) {
    const d = (await res.json().catch(() => ({}))).detail
    throw Error(
      Array.isArray(d)
        ? d.map((e: any) => e.loc?.slice(1).join('.') + ' ' + e.msg).join(', ')
        : typeof d === 'string'
          ? d
          : JSON.stringify(d) || res.statusText,
    )
  }
  return res.status === 204 ? (undefined as T) : res.json()
}
export function fmt(n: unknown, d = 3) {
  return typeof n === 'number' && Number.isFinite(n) ? n.toFixed(d) : '—'
}
export function time(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  })
}
export function chemistry(formula: string) {
  return formula.replace(/\d/g, (n) => '₀₁₂₃₄₅₆₇₈₉'[+n])
}
export function readable(value: unknown) {
  return value == null ? '—' : typeof value === 'object' ? JSON.stringify(value) : String(value)
}
export function idPart(id?: string | null) {
  return id?.slice(0, 10) || '—'
}
