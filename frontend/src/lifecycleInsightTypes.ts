// 22-Dec (owner's request items 3 and 6): the replies of the Product Lifecycle page's machine and quality popups -
//   GET /api/lifecycle/v2/machines  (portal/lifecycle_machines.py): every machine's running information, anomalies
//                                    (Isolation Forest) and the failure types that may occur (Random Forest);
//   GET /api/lifecycle/v2/quality   (portal/lifecycle_quality.py): one stage's quality KPIs and charts, drilled
//                                    stage -> code (defect / reason / check / category / failure mode) -> record.
// The KPI shape and the bases are the Lifecycle page's own (lifecycleTypes.ts).
import type { LifecycleBasis, LifecycleKpi, LifecycleMissing, LifecycleParams, LifecycleStageKey } from './lifecycleTypes'

export interface InsightSeries {
  name: string
  basis: LifecycleBasis
  values: (number | null)[]
  unit?: string
  axis?: 0 | 1
  dashed?: boolean
}

export type InsightChart =
  | {
    type: 'bars'; key: string; title: string; unit: string; basis: LifecycleBasis; categories: string[]; keys: string[]
    series: InsightSeries[]; horizontal: boolean; stacked: boolean; drill: string | null
  }
  | { type: 'trend'; key: string; title: string; unit: string; basis: LifecycleBasis; categories: string[]; series: InsightSeries[] }
  | {
    type: 'donut'; key: string; title: string; unit: string; basis: LifecycleBasis; drill: string | null
    parts: { label: string; value: number; basis: LifecycleBasis; key: string }[]
  }
  | {
    type: 'pareto'; key: string; title: string; unit: string; basis: LifecycleBasis; categories: string[]; values: number[]
    cumulative: (number | null)[]; keys: string[]; drill: string | null
  }
  | {
    type: 'readings'; key: string; title: string; unit: string; basis: LifecycleBasis; times: string[]; series: InsightSeries[]
    markers: { index: number; label: string; level: 'alarm' | 'unusual' | 'flag' }[]
    window: { from: number; to: number } | null; normal: number | null; keys?: string[]; drill: string | null
  }
  | {
    type: 'measures'; key: string; title: string; unit: string; basis: LifecycleBasis
    points: { label: string; unit: string | null; value: number | null; nominal: number | null; low: number | null; high: number | null; result: string | null }[]
  }

export interface InsightLink {
  label: string
  href: string
  page: string
  record_id: string | null
}

// ------------------------------------------------------------------------------------------------ machines

export type MachineLevel = 'all' | 'machine' | 'run' | 'alarm'

export interface MachineParams {
  machine?: string
  run?: string
  alarm?: string
}

export interface MachineFailure {
  failure_type: string
  readings: number
  avg_probability_pct: number | null
  max_probability_pct: number | null
  source: 'Random Forest' | 'Isolation Forest' | string
  basis: LifecycleBasis
}

export interface MachineCard {
  machine_id: string
  machine_name: string
  machine_type: string
  status: 'ok' | 'watch' | 'act' | 'no_data'
  status_text: string
  runs: number
  run_hours: number
  flagged_runs: number
  alarms: number
  open_alarms: number
  health_score: number | null
  likely_failure: MachineFailure | null
  failures?: MachineFailure[]
  last_run_end?: string | null
  work_centre?: string | null
}

export interface MachineRun {
  run_id: string
  machine_id: string
  product_code: string | null
  product_description?: string | null
  run_start: string
  run_end: string | null
  readings: number
  flagged_readings: number
  max_fault_probability: number | null
  unusual_readings: number
  alarms: number
  flagged_types?: string[]
}

export interface MachineAlarm {
  alarm_id: string
  run_id: string
  machine_id: string
  start_time: string
  end_time: string
  readings: number
  top_input_label: string | null
  deviation_pct: number | null
  max_anomaly_score: number | null
  named_fault: string | null
  status: string
  review: { verdict?: string | null; cause?: string | null; reviewed_at?: string | null; [k: string]: unknown } | null
}

export interface MachineEvent {
  event_id: number
  event_time: string
  event_type: string
  outcome: string | null
}

export interface MachineOrder {
  order_no: string
  item_code: string
  order_level: string
  status: string
  run_start: string | null
  input_qty: number | null
  good_qty: number | null
  scrap_qty: number | null
  downtime_min: number | null
  params?: LifecycleParams
}

export interface MachinesReply {
  ready: boolean
  error: string | null
  level: MachineLevel | null
  title: string
  basis_labels?: Partial<Record<LifecycleBasis, string>>
  period?: { from: string | null; to: string | null }
  as_of?: string | null
  kpis: LifecycleKpi[]
  charts: InsightChart[]
  machines: MachineCard[]
  runs?: MachineRun[]
  alarms?: MachineAlarm[]
  readings?: unknown[]
  events?: MachineEvent[]
  failures?: MachineFailure[]
  focus?: MachineAlarm | null
  orders?: { work_centre: { code: string; name: string } | null; items: MachineOrder[]; missing: string | null } | null
  up?: { label: string; params: MachineParams } | null
  through?: InsightLink[]
  notes?: string[]
  missing?: LifecycleMissing | null
  source?: { tables: string[]; as_of: string | null } | null
}

// ------------------------------------------------------------------------------------------------ quality

export type QualityLevel = 'stage' | 'code' | 'record'

export interface QualityItem {
  key: string
  label: string
  sub: string | null
  value: number | null
  unit: string
  text: string
  basis: LifecycleBasis
  level: 'code' | 'record' | 'serial' | 'lifecycle' | string
}

export interface QualityReply {
  ready: boolean
  error: string | null
  stage: LifecycleStageKey | null
  title?: string
  subtitle?: string
  level: QualityLevel | null
  code?: string | null
  record?: string | null
  available?: boolean
  related?: boolean
  basis_labels?: Partial<Record<LifecycleBasis, string>>
  kpis: LifecycleKpi[]
  charts: InsightChart[]
  items_title?: string
  items: QualityItem[]
  items_note?: string | null
  detail?: { label: string; value: string }[]
  up?: { label: string; code: string | null; record: string | null } | null
  across?: { stage: LifecycleStageKey; title: string; text: string; available: boolean; related: boolean }[]
  through?: InsightLink[]
  lifecycle?: { label: string; params: LifecycleParams }[]
  notes?: string[]
  missing?: LifecycleMissing | null
  source?: { tables: string[]; as_of: string | null } | null
}
