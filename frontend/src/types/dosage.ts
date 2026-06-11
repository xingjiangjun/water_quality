import type { RiskLevel } from './waterQuality'

export interface DosageRecommendationRequest {
  sample_time: string
  raw_turbidity: number
  raw_temperature: number
  raw_ph: number
  flow_rate: number
  target_effluent_turbidity: number
  min_dosage: number
  max_dosage: number
  dosage_step: number
  safety_margin: number
}

export interface CandidatePoint {
  dosage: number
  predicted_effluent_turbidity: number
}

export interface DosageRecommendationResponse {
  sample_time: string
  /** = sample_time + 48 min（滞后对齐） */
  target_time: string
  recommended_dosage: number
  predicted_effluent_turbidity: number
  target_effluent_turbidity: number
  safety_margin: number
  risk_level: RiskLevel
  candidate_curve: CandidatePoint[]
  model_name: string
  message: string
}
