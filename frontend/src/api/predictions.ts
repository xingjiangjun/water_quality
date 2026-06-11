import http from './http'
import type { TurbidityPredictionRequest, TurbidityPredictionResponse } from '@/types/prediction'

export async function predictEffluentTurbidity(
  payload: TurbidityPredictionRequest
): Promise<TurbidityPredictionResponse> {
  const { data } = await http.post<TurbidityPredictionResponse>(
    '/predictions/effluent-turbidity',
    payload
  )
  return data
}
