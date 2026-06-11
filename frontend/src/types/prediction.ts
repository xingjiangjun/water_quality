import type { ExplanationItem, RiskLevel } from './waterQuality'

/** 出水浊度预测请求：投药输入为 pac2 泵流量（dm³/min）+ 药液浓度（kg/L） */
export interface TurbidityPredictionRequest {
  sample_time: string
  raw_turbidity: number
  raw_temperature: number
  raw_ph: number
  flow_rate: number
  pac_pump_rate: number
  coagulant_concentration: number
}

export interface TurbidityPredictionResponse {
  sample_time: string
  /** = sample_time + 48 min（滞后对齐） */
  target_time: string
  predicted_effluent_turbidity: number
  /** 泵流量按当前水量折算出的投药指标 kg/kt */
  equivalent_dosage_kg_per_kt: number
  uncertainty_range: [number, number]
  risk_level: RiskLevel
  model_name: string
  explanation_items: ExplanationItem[]
  warnings: string[]
}
