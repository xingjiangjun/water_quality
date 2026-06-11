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
  fields: TableField[]
}

export interface DatasetSchemaResponse {
  tables: TableSchema[]
}

export interface SensorRecord {
  timestamp: string
  raw_turbidity: number
  raw_temperature: number
  raw_ph: number
  flow_rate: number
  coagulant_dosage: number
  effluent_turbidity: number
  predicted_effluent_turbidity: number
  conductivity: number
  alkalinity: number
  coagulant_type: string
  device_status: string
  remark?: string | null
}

export interface SensorRecordsResponse {
  total: number
  records: SensorRecord[]
}

export interface ModelStatus {
  model_name: string
  model_type: string
  status: string
  version: string
  last_updated: string
  input_schema: string
  output_schema: string
  notes: string
}
