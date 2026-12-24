// 09-Dec: what the Machine Maintenance page (Predictive Maintenance, /maintenance) reads from the API - read-only, no AI
// call. The machines, runs, readings and events are SIMULATED for the demo; the products are real item-master
// products (the same SAP item codes as the rest of the app). The model judges the condition of one reading (normal,
// or a tool wear / heat dissipation / power / overstrain fault pattern - 10-Dec: the last two added) - it does not
// forecast when a breakdown happens.
// Times are the server's 'YYYY-MM-DDTHH:MM:SS'; units: K, K, rpm, Nm, min.

/** The model's and the simulation's names of a condition. */
export type FailureType =
  | 'No Failure' | 'Tool Wear Failure' | 'Heat Dissipation Failure' | 'Power Failure' | 'Overstrain Failure' | (string & {})

export interface MaintenanceMachine extends MaintenanceMachineAnomaly {
  machine_id: string
  machine_name: string
  machine_type: string
  runs: number
  flagged_runs: number // runs with at least one reading the model flags
  last_run_end: string | null
  turning_centre?: boolean // 22-Dec: a turning centre (grouped in the Turning centre box on the start page)
}

export interface MaintenanceProduct {
  product_code: string // the SAP item code (item master)
  product_description: string
  runs: number
}

export interface MaintenanceFault {
  failure_type: FailureType
  caught: number // fault readings of the held-out runs the model flagged as this fault
  missed: number
  recall_pct: number
}

export interface MaintenanceModel {
  model: string
  test_runs: number // whole runs held out of the training
  accuracy_pct: number
  false_flag_pct: number // normal readings the model flagged as a fault
  faults: MaintenanceFault[]
}

/** GET /api/maintenance */
export interface MaintenanceOverview {
  ready: boolean
  simulated: boolean
  run_at: string | null
  machines: MaintenanceMachine[]
  products: MaintenanceProduct[]
  model: MaintenanceModel | null
  error: string | null
  // 15-Dec (null / missing with an older ML run): the Isolation Forest, the alarm levels and the reviews
  anomaly?: MaintenanceAnomaly | null
  alarm_levels?: MaintenanceAlarmLevel[] | null
  reviews?: MaintenanceReviews | null
}

/** How many readings of a run the model flags as one fault type (only the types it flags). */
export interface MaintenanceFlagType {
  failure_type: FailureType
  readings: number
}

export interface MaintenanceRun {
  run_id: string
  machine_id: string
  machine_name: string
  product_code: string
  product_description: string
  part?: { code: string; name: string } | null // 23-Dec: the machined part the run made (as on its MachineRun row)
  run_start: string
  run_end: string
  readings: number
  flagged_readings: number
  first_flag_time: string | null
  max_fault_probability: number // 0..1
  in_test: boolean // held out of the training: the model never saw this run
  flagged_types: MaintenanceFlagType[] // 10-Dec: the flagged readings per fault type (in the model card's order)
  // 15-Dec (missing with an older ML run): the Isolation Forest's unusual readings, alarms and unknown problems
  unusual_readings?: number | null
  alarms?: number | null
  unknown_problem_readings?: number | null
}

/** GET /api/maintenance/runs?machine=MC01 (or ?product=FG01484) */
export interface MaintenanceRuns {
  runs: MaintenanceRun[]
  error: string | null
}

export interface MaintenanceReading {
  reading_id: number
  reading_time: string
  air_temp_k: number
  process_temp_k: number
  rotational_speed_rpm: number
  torque_nm: number
  tool_wear_min: number
  predicted_failure_type: FailureType // the model's result
  fault_probability: number // 0..1
  actual_failure_type: FailureType // the simulated condition (the label)
  // 15-Dec (missing with an older ML run): the Isolation Forest's result and the input furthest from normal
  anomaly_score?: number | null
  unusual?: boolean | null
  alarm?: boolean | null // part of an alarm (3+ unusual readings in a row)
  status?: AnomalyStatus | null
  named_fault?: FailureType | null
  top_input?: string | null
  top_input_label?: string | null
  top_input_value?: number | null
  normal_value?: number | null
  deviation_pct?: number | null
}

export interface MaintenanceEvent {
  event_id: number
  event_time: string
  event_type: string // 'Fault flagged', 'Tool replacement', 'Cooling service', 'Drive service', 'Feed reduction'
  outcome: string
}

/** GET /api/maintenance/run?id=R0001 */
export interface MaintenanceRunDetail {
  run: MaintenanceRun
  readings: MaintenanceReading[]
  events: MaintenanceEvent[]
  alarms?: MaintenanceAlarm[] | null // 15-Dec: the run's alarms (missing with an older ML run)
  error: string | null
}

// ------------------------------------------------------------------------------------------------ 15-Dec
// The Isolation Forest (learns normal, flags unusual readings - no fault labels needed) next to the Random Forest, the
// alarms (3 or more unusual readings in a row in one run), the alarm levels and the technician's reviews. Every key is
// optional / null: an older ML run (or a backend without the anomaly tables) sends none of them and the page then
// looks exactly as before. All of it is SIMULATED demo data.

/** The Isolation Forest + Random Forest status of one reading. */
export type AnomalyStatus = 'Normal' | 'Known fault' | 'Unknown problem' | (string & {})

/** The held-out readings and runs at one alarm level ('fault' = the 4 known faults, 'unknown' = the new simulated
 *  fault the Random Forest is never taught). */
export interface AnomalyTest {
  fault_readings: number
  fault_readings_unusual: number
  unknown_readings: number
  unknown_readings_unusual: number
  normal_readings: number
  normal_readings_unusual: number
  false_alarm_pct: number // normal readings flagged unusual
  unusual_caught_pct: number // fault readings flagged unusual
  fault_runs: number
  fault_runs_alarmed: number
  unknown_runs: number
  unknown_runs_alarmed: number
  normal_runs: number
  normal_runs_alarmed: number
}

export interface MaintenanceAnomaly {
  model: string // 'Isolation Forest'
  trained_on_readings: number
  repeat_needed: number // unusual readings in a row that make an alarm (3)
  level: { level: string; percentile: number; threshold: number } // the chosen alarm level
  test: AnomalyTest | null
  rf_on_unknown: { readings: number; called_normal: number } | null // held-out unknown-fault readings the RF called normal
}

/** One alarm level (a percentile of the normal training scores), with its held-out results. */
export interface MaintenanceAlarmLevel {
  level: string // 'Very sensitive' .. 'Very strict'
  percentile: number
  threshold: number
  chosen: boolean
  false_alarm_pct: number
  unusual_caught_pct: number
  fault_runs: number
  fault_runs_alarmed: number
  unknown_runs: number
  unknown_runs_alarmed: number
  normal_runs: number
  normal_runs_alarmed: number
}

export interface MaintenanceReviewCause {
  cause: string
  readings: number // the reviewed (confirmed) readings with this cause
  learned: boolean // a class of the 'Random Forest + reviews' model
}

/** The second model, trained at the last ML run on the base training readings + the confirmed reviews. */
export interface MaintenanceReviewsModel extends MaintenanceModel {
  learned_causes: string[]
  unknown_named_pct: number | null // held-out unknown-fault readings it now names
}

export interface MaintenanceReviews {
  total: number
  confirmed: number
  false_alarms: number
  open_alarms: number // unknown-problem alarms without a review
  waiting_for_training: number // reviews saved after the latest ML run
  causes: MaintenanceReviewCause[]
  reviews_model: MaintenanceReviewsModel | null
}

/** The anomaly counts of a machine (0 when the anomaly tables are missing). */
export interface MaintenanceMachineAnomaly {
  normal_readings?: number | null
  known_fault_readings?: number | null
  unknown_problem_readings?: number | null
  alarms?: number | null
}

export type ReviewVerdict = 'confirmed' | 'false_alarm'

export interface MaintenanceAlarmReview {
  verdict: ReviewVerdict
  cause: string
  note: string
  reviewed_by: string | null // username
  reviewed_at: string
  demo: boolean // made by the demo seed command
}

/** An alarm: 3 or more unusual readings in a row in one run. */
export interface MaintenanceAlarm {
  alarm_id: string // 'A-R0090-4321'
  run_id: string
  machine_id: string
  machine_name?: string
  product_code?: string
  first_reading_id: number
  last_reading_id: number
  start_time: string
  end_time: string
  readings: number
  top_input: string | null
  top_input_label: string | null
  deviation_pct: number | null
  max_anomaly_score: number | null
  named_fault: FailureType | null
  status: AnomalyStatus // 'Known fault' | 'Unknown problem'
  in_test: boolean
  review: MaintenanceAlarmReview | null
}

// ---------- 22-Dec: the Machines flow (GET /api/maintenance/machines, /api/maintenance/machine/runs) ----------

export type MachineAge = 'newer' | 'older'
export type MachineTypeKey = 'turning' | 'machining'
export type CategoryKey = 'normal' | 'tool_wear' | 'heat_dissipation' | 'power' | 'overstrain'

/** One category of a machine: Normal (runs with nothing flagged) or a fault type (runs with a reading flagged so). */
export interface MachineCategory {
  key: CategoryKey
  failure_type: FailureType
  name: string // 'Normal', 'Tool wear', 'Heat dissipation', 'Power', 'Overstrain'
  runs: number
  readings: number // a fault type: its flagged readings; Normal: every reading of its runs
}

export interface MachineInfo {
  machine_id: string
  machine_name: string // 'Turning centre L-01', 'Machining Centre VMC-03'
  machine_type: string
  type_key: MachineTypeKey
  runs: number
  flagged_runs: number
  flagged_readings: number
  first_run: string | null
  last_run: string | null
  age: MachineAge | null // within its type, from the first run: the later one is the newer machine
  label: string // 'MC01 (newer)'
  categories?: MachineCategory[] // Normal first, then the fault types by runs (only those with runs)
  blocks?: MachineBlock[] // 24-Dec: per 14 days, the last 6 months (the same blocks for every machine)
}

/** 24-Dec: a machine's scored runs and flagged runs in one 14-day block (the machine tile's sparkline). */
export interface MachineBlock { period: string; to: string; runs: number; flagged_runs: number }

/** One 14-day block: its first and last day ('2026-10-12', '2026-10-25'), the machine's scored runs and flagged runs
 *  in it (the machine card's counting) and their share; rate_pct null = no run in it (a gap). */
export interface ForecastPeriod { period: string; to: string; runs: number; flagged_runs: number; rate_pct: number | null }

export interface ForecastSeries {
  machine_id: string
  label: string
  age: MachineAge | null
  history: ForecastPeriod[] // per 14 days, 6 months: the share of runs that are flagged (%)
  forecast: { period: string; to: string; rate_pct: number | null }[] // the next 8 weeks: the machine's one-year average
}

export interface MachineForecast {
  period: '14 days'
  method: string
  horizon: number
  as_of: string // the day of the newest reading of any machine
  average_blocks: number // the forecast averages this many blocks (26 = one year)
  series: ForecastSeries[]
}

export interface MachineTypeGroup {
  key: MachineTypeKey
  name: string // 'Turning centre' | 'Machining Centre'
  runs: number
  flagged_runs: number
  machines: MachineInfo[]
  forecast: MachineForecast | null // only the machines with runs; null: none
}

/** GET /api/maintenance/machines */
export interface MachinesReply {
  ready: boolean
  types: MachineTypeGroup[]
  error: string | null
}

export interface MachineRun {
  run_id: string
  run_start: string
  run_end: string
  readings: number
  flagged: number // readings flagged as this category (0 for Normal)
  max_probability: number | null // 0..1
  in_test: boolean
  part: { code: string; name: string } | null // the machined part the run made (from the product's BOM)
  product_code: string
}

/** GET /api/maintenance/machine/runs?id=MC03&category=power&offset=0&limit=3 */
export interface MachineRunsReply {
  machine: MachineInfo | null
  category: MachineCategory | null
  runs: MachineRun[]
  offset: number
  limit: number
  total: number
  error: string | null
}
