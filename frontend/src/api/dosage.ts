import http from './http'
import type { DosageRecommendationRequest, DosageRecommendationResponse } from '@/types/dosage'

export async function recommendDosage(
  payload: DosageRecommendationRequest
): Promise<DosageRecommendationResponse> {
  const { data } = await http.post<DosageRecommendationResponse>('/dosage/recommendation', payload)
  return data
}
