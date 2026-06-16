import type { FlocImageFeatures } from './image'
import type { RiskLevel } from './waterQuality'

export interface MultimodalPredictionResponse {
  sample_time: string
  /** = sample_time + 24 min */
  image_time: string
  /** = sample_time + 48 min */
  target_time: string
  predicted_effluent_turbidity: number
  uncertainty_range: [number, number]
  risk_level: RiskLevel
  image_quality_score: number
  floc_state: string
  features: FlocImageFeatures
  model_name: string
  message: string
}
