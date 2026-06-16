import http from './http'
import type { FlocImageAssessmentResponse } from '@/types/image'

export interface FlocAssessmentForm {
  file: File
  image_time: string
  camera_id: string
  camera_position: string
}

export async function assessFlocImage(form: FlocAssessmentForm): Promise<FlocImageAssessmentResponse> {
  const formData = new FormData()
  formData.append('file', form.file)
  formData.append('image_time', form.image_time)
  formData.append('camera_id', form.camera_id)
  formData.append('camera_position', form.camera_position)
  const { data } = await http.post<FlocImageAssessmentResponse>('/images/floc-assessment', formData, {
    headers: { 'Content-Type': 'multipart/form-data' }
  })
  return data
}
