import type { ExplanationItem, RiskLevel, WaterQualityInput } from './waterQuality'

export interface TurbidityPredictionRequest extends WaterQualityInput {
  coagulant_dosage: number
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
