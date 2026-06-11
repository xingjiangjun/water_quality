/** t 时刻原水水质与投药条件 */
export interface WaterQualityInput {
  sample_time: string
  raw_turbidity: number
  raw_temperature: number
  raw_ph: number
  flow_rate: number
  coagulant_dosage?: number | null
  conductivity?: number | null
  alkalinity?: number | null
  coagulant_type?: string | null
  coagulant_concentration?: number | null
}

export type RiskLevel = 'low' | 'medium' | 'high' | 'unknown'

export interface ExplanationItem {
  feature: string
  effect: string
}
