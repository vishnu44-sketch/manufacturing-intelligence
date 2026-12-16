// 15-Dec: the Machine Health replies with the Isolation Forest (the shared contract of 15-Dec): the overview's
// 'anomaly', 'alarm_levels', 'reviews' and the machines' counts, the alarms list, a run with unusual readings and an
// alarm, and a saved review. All SIMULATED, as the page's data.
import type {
  MaintenanceAlarm, MaintenanceAlarmLevel, MaintenanceAlarms, MaintenanceOverview, MaintenanceReading, MaintenanceReviews,
  MaintenanceRun, MaintenanceRunDetail,
} from '../maintenanceTypes'

export const ALARM_LEVELS: MaintenanceAlarmLevel[] = [
  { level: 'Very sensitive', percentile: 95, threshold: 0.512, chosen: false, false_alarm_pct: 5.2, unusual_caught_pct: 81.3,
    fault_runs: 6, fault_runs_alarmed: 6, unknown_runs: 5, unknown_runs_alarmed: 5, normal_runs: 8, normal_runs_alarmed: 3 },
  { level: 'Sensitive', percentile: 97.5, threshold: 0.531, chosen: false, false_alarm_pct: 2.6, unusual_caught_pct: 74.0,
    fault_runs: 6, fault_runs_alarmed: 6, unknown_runs: 5, unknown_runs_alarmed: 5, normal_runs: 8, normal_runs_alarmed: 2 },
  // sent out of order on purpose: the page sorts by percentile
  { level: 'Strict', percentile: 99.5, threshold: 0.571, chosen: false, false_alarm_pct: 0.6, unusual_caught_pct: 58.2,
    fault_runs: 6, fault_runs_alarmed: 4, unknown_runs: 5, unknown_runs_alarmed: 4, normal_runs: 8, normal_runs_alarmed: 0 },
  { level: 'Balanced', percentile: 99, threshold: 0.552, chosen: true, false_alarm_pct: 1.1, unusual_caught_pct: 66.7,
    fault_runs: 6, fault_runs_alarmed: 5, unknown_runs: 5, unknown_runs_alarmed: 5, normal_runs: 8, normal_runs_alarmed: 1 },
  { level: 'Very strict', percentile: 99.9, threshold: 0.603, chosen: false, false_alarm_pct: 0.1, unusual_caught_pct: 41.5,
    fault_runs: 6, fault_runs_alarmed: 3, unknown_runs: 5, unknown_runs_alarmed: 2, normal_runs: 8, normal_runs_alarmed: 0 },
]

export const REVIEWS: MaintenanceReviews = {
  total: 7, confirmed: 5, false_alarms: 2, open_alarms: 4, waiting_for_training: 1,
  causes: [{ cause: 'Bearing wear', readings: 31, learned: true }, { cause: 'Coolant blockage', readings: 3, learned: false }],
  reviews_model: {
    model: 'Random Forest + reviews', test_runs: 9, accuracy_pct: 94.8, false_flag_pct: 1.9,
    faults: [
      { failure_type: 'Tool Wear Failure', caught: 41, missed: 9, recall_pct: 82 },
      { failure_type: 'Bearing wear', caught: 28, missed: 7, recall_pct: 80 },
    ],
    learned_causes: ['Bearing wear'], unknown_named_pct: 80,
  },
}

/** The overview with the Isolation Forest: build it on the page's plain overview (the tests' OVERVIEW). */
export function withAnomaly(base: MaintenanceOverview): MaintenanceOverview {
  return {
    ...base,
    machines: base.machines.map((m, i) => (i === 0
      ? { ...m, normal_readings: 1180, known_fault_readings: 64, unknown_problem_readings: 22, alarms: 3 }
      : { ...m, normal_readings: 760, known_fault_readings: 12, unknown_problem_readings: 0, alarms: 0 })),
    anomaly: {
      model: 'Isolation Forest', trained_on_readings: 2412, repeat_needed: 3,
      level: { level: 'Balanced', percentile: 99, threshold: 0.552 },
      test: {
        fault_readings: 120, fault_readings_unusual: 80, unknown_readings: 35, unknown_readings_unusual: 31,
        normal_readings: 900, normal_readings_unusual: 10, false_alarm_pct: 1.1, unusual_caught_pct: 66.7,
        fault_runs: 6, fault_runs_alarmed: 5, unknown_runs: 5, unknown_runs_alarmed: 5, normal_runs: 8, normal_runs_alarmed: 1,
      },
      rf_on_unknown: { readings: 35, called_normal: 33 },
    },
    alarm_levels: ALARM_LEVELS,
    reviews: REVIEWS,
  }
}

export const OPEN_ALARM: MaintenanceAlarm = {
  alarm_id: 'A-R0090-4321', run_id: 'R0090', machine_id: 'MC01', machine_name: 'CNC Lathe 1', product_code: 'FG01484',
  first_reading_id: 4321, last_reading_id: 4326, start_time: '2026-11-02T09:00:00', end_time: '2026-11-02T11:30:00',
  readings: 6, top_input: 'temp_gap_k', top_input_label: 'Temperature gap', deviation_pct: 40.2, max_anomaly_score: 0.68,
  named_fault: 'No Failure', status: 'Unknown problem', in_test: true, review: null,
}

export const DEMO_ALARM: MaintenanceAlarm = {
  ...OPEN_ALARM, alarm_id: 'A-R0089-4200', run_id: 'R0089', first_reading_id: 4200, last_reading_id: 4204, in_test: false,
  top_input_label: 'Torque', deviation_pct: 12.5,
  review: { verdict: 'confirmed', cause: 'Bearing wear', note: '', reviewed_by: 'demo', reviewed_at: '2026-12-15T09:00:00', demo: true },
}

export const FALSE_ALARM: MaintenanceAlarm = {
  ...OPEN_ALARM, alarm_id: 'A-R0092-4500', run_id: 'R0092', machine_id: 'MC02', machine_name: 'Milling Centre 2',
  top_input_label: 'Rotational speed', deviation_pct: -8, in_test: false, status: 'Unknown problem',
  review: { verdict: 'false_alarm', cause: '', note: 'Coolant changed', reviewed_by: 'asha', reviewed_at: '2026-12-15T10:00:00', demo: false },
}

export const ALARMS_OPEN: MaintenanceAlarms = { alarms: [OPEN_ALARM], causes: ['Bearing wear', 'Coolant blockage'], error: null }
export const ALARMS_REVIEWED: MaintenanceAlarms = { alarms: [DEMO_ALARM, FALSE_ALARM], causes: ['Bearing wear'], error: null }
export const ALARMS_ALL: MaintenanceAlarms = { alarms: [OPEN_ALARM, DEMO_ALARM, FALSE_ALARM], causes: ['Bearing wear'], error: null }

const anomalyReading = (i: number, extra: Partial<MaintenanceReading>): MaintenanceReading => ({
  reading_id: 4318 + i, reading_time: `2026-11-02T${String(8 + Math.floor(i / 2)).padStart(2, '0')}:${i % 2 ? '30' : '00'}:00`,
  air_temp_k: 298.2, process_temp_k: 308.4 + i, rotational_speed_rpm: 1500, torque_nm: 40 + i, tool_wear_min: 20 + i,
  predicted_failure_type: 'No Failure', fault_probability: 0.03, actual_failure_type: i >= 3 ? 'Bearing Fault' : 'No Failure',
  anomaly_score: 0.41, unusual: false, alarm: false, status: 'Normal', named_fault: 'No Failure',
  top_input: 'torque_nm', top_input_label: 'Torque', top_input_value: 40 + i, normal_value: 40, deviation_pct: i * 2.5,
  ...extra,
})

export const ANOMALY_RUN: MaintenanceRun = {
  run_id: 'R0090', machine_id: 'MC01', machine_name: 'CNC Lathe 1', product_code: 'FG01484', product_description: 'Gear pump GP-120',
  run_start: '2026-11-02T08:00:00', run_end: '2026-11-02T12:00:00', readings: 8, flagged_readings: 0, first_flag_time: null,
  max_fault_probability: 0.05, in_test: true, flagged_types: [], unusual_readings: 4, alarms: 1, unknown_problem_readings: 4,
}

export const ANOMALY_DETAIL: MaintenanceRunDetail = {
  run: ANOMALY_RUN,
  readings: [
    anomalyReading(0, {}),
    anomalyReading(1, { unusual: true, anomaly_score: 0.57, status: 'Unknown problem' }), // a lone unusual reading: no alarm
    anomalyReading(2, {}),
    anomalyReading(3, { unusual: true, alarm: true, anomaly_score: 0.6, status: 'Unknown problem', top_input_label: 'Temperature gap', deviation_pct: 30.4, top_input_value: 13.2, normal_value: 10.1 }),
    anomalyReading(4, { unusual: true, alarm: true, anomaly_score: 0.66, status: 'Unknown problem', top_input_label: 'Temperature gap', deviation_pct: 40.2 }),
    anomalyReading(5, { unusual: true, alarm: true, anomaly_score: 0.68, status: 'Unknown problem', top_input_label: 'Temperature gap', deviation_pct: 38 }),
    anomalyReading(6, {}),
    anomalyReading(7, {}),
  ],
  events: [{ event_id: 9, event_time: '2026-11-02T11:00:00', event_type: 'Bearing service', outcome: 'Return to normal operation' }],
  alarms: [OPEN_ALARM],
  error: null,
}
