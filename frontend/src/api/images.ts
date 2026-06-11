import http from './http'
import type { FlocImageAssessmentResponse } from '@/types/image'

export interface FlocAssessmentForm {
  file: File
  image_time: string
  camera_id: string
  camera_position: string
  raw_turbidity?: number | null
  raw_temperature?: number | null
  raw_ph?: number | null
  flow_rate?: number | null
  coagulant_dosage?: number | null
}

export async function assessFlocImage(form: FlocAssessmentForm): Promise<FlocImageAssessmentResponse> {
  const formData = new FormData()
  formData.append('file', form.file)
  formData.append('image_time', form.image_time)
  formData.append('camera_id', form.camera_id)
  formData.append('camera_position', form.camera_position)
  for (const key of ['raw_turbidity', 'raw_temperature', 'raw_ph', 'flow_rate', 'coagulant_dosage'] as const) {
    const value = form[key]
    if (value !== null && value !== undefined) formData.append(key, String(value))
  }
  const { data } = await http.post<FlocImageAssessmentResponse>('/images/floc-assessment', formData, {
    headers: { 'Content-Type': 'multipart/form-data' }
  })
  return data
}
