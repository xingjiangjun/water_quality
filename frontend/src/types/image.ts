import type { RiskLevel } from './waterQuality'

export interface FlocImageFeatures {
  floc_count: number
  mean_area: number
  texture_entropy: number
  blur_score: number
}

export interface FlocImageAssessmentResponse {
  image_id: string
  image_time: string
  /** = image_time + 24 min（图像到出水的滞后） */
  target_time: string
  image_quality_score: number
  floc_state: string
  predicted_effluent_turbidity: number | null
  prediction_status: string
  risk_level: RiskLevel
  features: FlocImageFeatures
  model_name: string
  message: string
}
