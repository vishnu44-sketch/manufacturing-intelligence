// 09-Dec: what the Machine Health page (Predictive Maintenance, /maintenance) reads from the API - read-only, no AI
// call. The machines, runs, readings and events are SIMULATED for the demo; the products are real item-master
// products (the same SAP item codes as the rest of the app). The model judges the condition of one reading (normal,
// or a tool wear / heat dissipation / power / overstrain fault pattern - 10-Dec: the last two added) - it does not
// forecast when a breakdown happens.
// Times are the server's 'YYYY-MM-DDTHH:MM:SS'; units: K, K, rpm, Nm, min.

/** The model's and the simulation's names of a condition. */
export type FailureType =
  | 'No Failure' | 'Tool Wear Failure' | 'Heat Dissipation Failure' | 'Power Failure' | 'Overstrain Failure' | (string & {})

export interface MaintenanceMachine {
  machine_id: string
  machine_name: string
  machine_type: string
  runs: number
  flagged_runs: number // runs with at least one reading the model flags
  last_run_end: string | null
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
  run_start: string
  run_end: string
  readings: number
  flagged_readings: number
  first_flag_time: string | null
  max_fault_probability: number // 0..1
  in_test: boolean // held out of the training: the model never saw this run
  flagged_types: MaintenanceFlagType[] // 10-Dec: the flagged readings per fault type (in the model card's order)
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
  error: string | null
}
