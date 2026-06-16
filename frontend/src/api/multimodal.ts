import http from './http'
import type { MultimodalPredictionResponse } from '@/types/multimodal'

export interface MultimodalForm {
  file: File
  sample_time: string
  raw_turbidity: number
  raw_temperature: number
  raw_ph: number
  flow_rate: number
  coagulant_dosage_kg_per_kt: number
}

export async function predictMultimodal(form: MultimodalForm): Promise<MultimodalPredictionResponse> {
  const fd = new FormData()
  fd.append('file', form.file)
  fd.append('sample_time', form.sample_time)
  fd.append('raw_turbidity', String(form.raw_turbidity))
  fd.append('raw_temperature', String(form.raw_temperature))
  fd.append('raw_ph', String(form.raw_ph))
  fd.append('flow_rate', String(form.flow_rate))
  fd.append('coagulant_dosage_kg_per_kt', String(form.coagulant_dosage_kg_per_kt))
  const { data } = await http.post<MultimodalPredictionResponse>('/multimodal/predict', fd, {
    headers: { 'Content-Type': 'multipart/form-data' }
  })
  return data
}
