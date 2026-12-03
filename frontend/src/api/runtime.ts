import http from './http'

export interface RuntimeAlarm {
  id: string
  kind: string
  severity: 'green' | 'red' | string
  message: string
  status: 'active' | 'resolved' | string
  created_at: string
  resolved_at?: string | null
  resolved_by?: string | null
  resolution_note?: string | null
  recommended_dosage_kg_per_kt?: number | null
  actual_dosage_kg_per_kt?: number | null
  actual_applied_at?: string | null
  expected_result_at?: string | null
  condition_status?: 'ongoing' | 'recovered' | 'interrupted'
  scope?: string
}

export interface RuntimeHumanAction {
  action_id: string
  cycle_id: string
  operator_name: string
  actual_dosage_kg_per_kt: number
  actual_applied_at?: string | null
  expected_result_at?: string | null
  is_simulation: boolean
  association_status: 'missing_application_time' | 'awaiting_measurement' | 'observed'
  observed_effluent?: { timestamp: string; value: number; source?: string } | null
}

export async function fetchRuntimeActions(page = 1, pageSize = 20) {
  const { data } = await http.get<{ items: RuntimeHumanAction[]; total: number }>('/runtime/human-actions', { params: { page, page_size: pageSize } })
  return data
}

export interface RuntimeConfig {
  pac_concentration_kg_per_l: number
  default_dosing_index_kg_per_kt: number
  alarm_low_turbidity: number
  alarm_high_turbidity: number
  alarm_consecutive_count: number
  missing_sensor_minutes: number
  missing_image_minutes: number
  prediction_interval_minutes: number
  shadow_primary_task?: 'turbidity_prediction' | 'multimodal'
  image_lag_minutes: number
  effluent_lag_minutes: number
  water_source: { enabled: boolean; type?: string | null; url?: string | null; path?: string | null }
  image_source: { enabled: boolean; type?: string | null; url?: string | null; path?: string | null }
}

export interface RuntimeSourceStatus {
  enabled: boolean
  configured: boolean
  type?: string | null
  location?: string | null
  last_received_at?: string | null
  health: 'ready' | 'not_configured' | 'unreachable' | string
}

export interface RuntimeStorageStatus {
  database: string
  journal_mode: string
  size_bytes: number
  counts: { cycles: number; predictions: number; alarms: number; runtime_events: number }
  legacy_json_retained: boolean
}

export interface RuntimeCycle {
  cycle_id: string
  sample_time?: string
  image_time?: string
  target_time?: string
  status: string
  prediction_due?: boolean
  water?: Record<string, unknown>
  image?: Record<string, unknown>
  predictions?: Record<string, unknown>[]
  recommendation?: Record<string, unknown>
  human_action?: Record<string, unknown>
  effluent?: Record<string, unknown>
}

export interface RuntimePrediction {
  prediction_id: string
  cycle_id: string
  sample_time?: string
  target_time?: string
  image_time?: string
  predicted_turbidity: number | null
  model_name?: string
  source?: string
  input_snapshot?: Record<string, unknown>
  recommendation?: number | null
  human_action?: number | null
}

export async function fetchRuntimeConfig() {
  const { data } = await http.get<RuntimeConfig>('/runtime/config')
  return data
}

export async function updateRuntimeConfig(payload: Partial<RuntimeConfig>) {
  const { data } = await http.patch<RuntimeConfig>('/runtime/config', payload)
  return data
}

export async function fetchRuntimeSourceStatus() {
  const { data } = await http.get<{ water: RuntimeSourceStatus; image: RuntimeSourceStatus }>('/runtime/sources/status')
  return data
}

export async function checkRuntimeSource(source: 'water' | 'image') {
  const { data } = await http.post<{ source: string; ok: boolean; status: string; message: string; location?: string }>('/runtime/sources/check', { source })
  return data
}

export async function fetchRuntimeStorageStatus() {
  const { data } = await http.get<RuntimeStorageStatus>('/runtime/storage/status')
  return data
}

export async function backupRuntimeStorage() {
  const { data } = await http.post<{ path: string; size_bytes: number; created_at: string }>('/runtime/storage/backup')
  return data
}

export async function fetchRuntimeCycles(page = 1, pageSize = 20) {
  const { data } = await http.get<{ items: RuntimeCycle[]; total: number; page: number; page_size: number }>('/runtime/cycles', { params: { page, page_size: pageSize } })
  return data
}

export async function fetchRuntimePredictions(page = 1, pageSize = 20) {
  const { data } = await http.get<{ items: RuntimePrediction[]; total: number; page: number; page_size: number }>('/runtime/predictions', { params: { page, page_size: pageSize } })
  return data
}

export async function runDemoCycle(payload: {
  sample_time: string
  raw_turbidity?: number
  raw_temperature?: number
  raw_ph?: number
  flow_rate_m3h?: number
  pac_pump_rate_dm3_min?: number
  predicted_turbidity?: number
  observed_effluent_turbidity?: number
  operator_name?: string
  actual_dosage_kg_per_kt?: number
}) {
  const { data } = await http.post('/runtime/demo-cycle', payload)
  return data
}

export interface SimulationStatus {
  status: 'idle' | 'running' | 'paused' | 'stopping' | 'stopped' | 'completed' | 'failed'
  simulation_id?: string | null
  processed_minutes: number
  duration_minutes: number
  current_time?: string | null
  message: string
  progress_percent: number
}

export async function startContinuousSimulation(payload: {
  duration_minutes: number
  step_interval_ms: number
  force_alarm_every_minutes?: number | null
  auto_human_action: boolean
  mode: 'synthetic' | 'replay'
  input_path?: string | null
}) {
  const { data } = await http.post<SimulationStatus>('/runtime/simulation/start', payload)
  return data
}

export async function fetchSimulationStatus() {
  const { data } = await http.get<SimulationStatus>('/runtime/simulation/status')
  return data
}

export async function controlSimulation(action: 'pause' | 'resume' | 'stop') {
  const { data } = await http.post<SimulationStatus>(`/runtime/simulation/${action}`)
  return data
}

export interface RuntimeAlarmPage {
  active: boolean
  items: RuntimeAlarm[]
  total: number
  page: number
  page_size: number
  counts: { all: number; active: number; resolved: number }
}

export async function fetchRuntimeAlarms(
  activeOnly = true,
  options?: { status?: 'all' | 'active' | 'resolved'; query?: string; page?: number; pageSize?: number }
) {
  const { data } = await http.get<RuntimeAlarmPage>('/runtime/alarms', {
    params: {
      active_only: activeOnly,
      status: options?.status ?? 'all',
      q: options?.query ?? '',
      page: options?.page ?? 1,
      page_size: options?.pageSize ?? 20
    }
  })
  return data
}

export async function resolveRuntimeAlarm(id: string, operatorName: string, actualDosage: number | null, note?: string, actualAppliedAt?: string, adjusted = true) {
  const { data } = await http.post<RuntimeAlarm>(`/runtime/alarms/${encodeURIComponent(id)}/resolve`, {
    operator_name: operatorName,
    actual_dosage_kg_per_kt: actualDosage,
    adjusted,
    note,
    actual_applied_at: actualAppliedAt
  })
  return data
}
