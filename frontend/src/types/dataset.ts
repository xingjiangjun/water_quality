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
  /** 预测列来源：激活模型名 / null（无激活模型，不绘预测线） */
  prediction_source?: string | null
  records: SensorRecord[]
}

export interface ModelSlot {
  task: string
  title: string
  uses: string
  dataset: string
  active: {
    experiment_id: string
    name: string
    algorithm_label: string
    test_mae: number
    test_rmse: number
    created_at: string
    features: string[]
  } | null
}

export interface ModelExperimentRow {
  experiment_id: string
  name: string
  algorithm_label: string
  dataset_name: string
  target_task: string
  test_mae: number
  test_rmse: number
  created_at: string
}

export interface ModelStatusResponse {
  slots: ModelSlot[]
  experiments: ModelExperimentRow[]
  total_experiments: number
}
