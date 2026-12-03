export interface ParamSpec {
  name: string
  label: string
  type: 'int' | 'float'
  default: number
  min: number | null
  max: number | null
}

export interface AlgorithmInfo {
  name: string
  label: string
  description: string
  handles_nan: boolean
  is_baseline: boolean
  param_specs: ParamSpec[]
}

export interface FeatureCatalogItem {
  name: string
  label: string
  unit: string
  default: boolean
  group: 'recommended' | 'lever' | 'discouraged' | 'history'
  required: boolean
  reason: string
}

export interface DatasetInfo {
  name: string
  title: string
  path: string
  rows: number
  start: string
  end: string
  time_column: string
  target_task: string
  feature_catalog: FeatureCatalogItem[]
}

export interface Metrics {
  mae: number
  rmse: number
  r2: number
  mape: number
  within_tolerance_pct: number
  tolerance_ntu: number
  folds?: number
}

export interface ExperimentData {
  total_rows: number
  used_rows: number
  dropped_rows: number
  start: string
  end: string
  train_rows: number
  test_rows: number
  split_time: string
}

export interface ScatterPoint {
  actual: number
  predicted: number
}

export interface Experiment {
  experiment_id: string
  name: string
  algorithm: string
  algorithm_label: string
  is_baseline: boolean
  dataset_name: string
  features: string[]
  params: Record<string, number>
  train_ratio: number
  created_at: string
  data: ExperimentData
  train_metrics: Metrics
  test_metrics: Metrics
  cv_metrics: Metrics | { skipped: true; reason: string } | null
  deployed_on_full_data?: boolean
  /** 该实验服务的任务：出水浊度预测 / 加药推荐 / 矾花评估 / 多模态 */
  target_task: string
  /** 残差建模的基准列；非空表示模型学的是相对该列的变化量 */
  residual_base?: string | null
  feature_importance: Record<string, number> | null
  scatter?: ScatterPoint[]
  is_active?: boolean
  activatable?: boolean
  blocking_features?: string[]
}

export interface TrainRequest {
  name: string
  dataset_name: string
  algorithm: string
  features: string[]
  params: Record<string, number>
  train_ratio: number
  start_time?: string | null
  end_time?: string | null
}
