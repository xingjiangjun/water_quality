export interface TableField {
  name: string
  type: string
  unit?: string | null
  description: string
}

export interface TableSchema {
  table_name: string
  title: string
  purpose: string
  /** real: 已有真实数据 / planned: 规划中（mock） */
  status: string
  fields: TableField[]
}

export interface DatasetSchemaResponse {
  tables: TableSchema[]
}

/** 分钟级合并记录，对应流水线输出 merged_sensor.csv */
export interface SensorRecord {
  timestamp: string
  raw_turbidity: number
  raw_temperature?: number | null
  raw_ph: number
  flow_rate: number
  pac_pump_rate: number
  coagulant_dosage_kg_per_kt: number
  clarifier_turbidity?: number | null
  effluent_turbidity: number
  predicted_effluent_turbidity?: number | null
  dosing_index_kg_per_kt?: number | null
  data_source: string
}

export interface SensorRecordsResponse {
  total: number
  /** real: 流水线处理的真实数据 / mock: 演示数据 */
  data_source: string
  records: SensorRecord[]
}

export interface ModelStatus {
  model_name: string
  task: string
  task_title: string
  model_type: string
  status: string
  version: string
  last_updated: string
  input_schema: string
  output_schema: string
  notes: string
  selectable: boolean
  is_active: boolean
}
