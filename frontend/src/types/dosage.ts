import type { RiskLevel } from './waterQuality'

export interface DosageRecommendationRequest {
  sample_time: string
  raw_turbidity: number
  raw_temperature: number
  raw_ph: number
  flow_rate: number
  target_effluent_turbidity: number
  /** 投药指标搜索范围与步长，单位 kg/kt */
  min_dosage: number
  max_dosage: number
  dosage_step: number
  safety_margin: number
  /** PAC 药液浓度 kg/L，用于换算泵流量 */
  coagulant_concentration: number
}

export interface CandidatePoint {
  dosage: number
  predicted_effluent_turbidity: number
}

export interface DosageRecommendationResponse {
  sample_time: string
  /** = sample_time + 48 min（滞后对齐） */
  target_time: string
  /** 推荐投药指标 kg/kt */
  recommended_dosage: number
  /** 当前水量下对应的加药泵流量 dm³/min */
  equivalent_pump_rate_lpm: number
  predicted_effluent_turbidity: number
  target_effluent_turbidity: number
  safety_margin: number
  risk_level: RiskLevel
  /** 模型对投药量是否敏感；false 时推荐不可靠，仅供参考 */
  dose_sensitive?: boolean
  candidate_curve: CandidatePoint[]
  model_name: string
  explanation_items: { feature: string; effect: string }[]
  message: string
}
