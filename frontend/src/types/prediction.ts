import type { ExplanationItem, RiskLevel } from './waterQuality'

/** 出水浊度预测请求：投药输入直接为折算加药指标 kg/kt（与模型特征、加药推荐同口径） */
export interface TurbidityPredictionRequest {
  sample_time: string
  raw_turbidity: number
  raw_temperature: number
  raw_ph: number
  flow_rate: number
  coagulant_dosage_kg_per_kt: number
  current_effluent_turbidity?: number | null
}

export interface TurbidityPredictionResponse {
  sample_time: string
  /** = sample_time + 48 min（滞后对齐） */
  target_time: string
  predicted_effluent_turbidity: number
  uncertainty_range: [number, number]
  risk_level: RiskLevel
  model_name: string
  explanation_items: ExplanationItem[]
  warnings: string[]
}
