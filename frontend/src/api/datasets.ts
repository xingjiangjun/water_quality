import http from './http'
import type { DatasetSchemaResponse, ModelStatus, SensorRecordsResponse } from '@/types/dataset'

export async function fetchDatasetSchema(): Promise<DatasetSchemaResponse> {
  const { data } = await http.get<DatasetSchemaResponse>('/datasets/schema')
  return data
}

export async function fetchMockSensorRecords(limit = 96): Promise<SensorRecordsResponse> {
  const { data } = await http.get<SensorRecordsResponse>('/datasets/mock/sensor-records', {
    params: { limit }
  })
  return data
}

export async function fetchModelStatus(): Promise<ModelStatus[]> {
  const { data } = await http.get<ModelStatus[]>('/models/status')
  return data
}
