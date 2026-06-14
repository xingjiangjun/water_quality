import http from './http'
import type { DatasetSchemaResponse, ModelStatus, SensorRecordsResponse } from '@/types/dataset'
import type {
  DataFileInfo,
  PipelineJobState,
  PipelineReport,
  PipelineRunParams,
  RangeRule
} from '@/types/pipeline'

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

export async function setActiveModel(task: string, modelName: string): Promise<ModelStatus[]> {
  const { data } = await http.put<ModelStatus[]>('/models/active', {
    task,
    model_name: modelName
  })
  return data
}

// ===== 数据清洗流水线 =====

export async function listDataFiles(): Promise<DataFileInfo[]> {
  const { data } = await http.get<DataFileInfo[]>('/datasets/files')
  return data
}

export async function uploadDataFile(file: File): Promise<DataFileInfo> {
  const formData = new FormData()
  formData.append('file', file)
  const { data } = await http.post<DataFileInfo>('/datasets/files', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 60000
  })
  return data
}

export async function deleteDataFile(fileId: string): Promise<void> {
  await http.delete(`/datasets/files/${fileId}`)
}

export async function fetchDefaultCleaningRules(): Promise<RangeRule[]> {
  const { data } = await http.get<RangeRule[]>('/pipeline/cleaning-rules')
  return data
}

/** 启动后台清洗任务，立即返回任务状态（不阻塞等待完成） */
export async function startPipeline(params: PipelineRunParams): Promise<PipelineJobState> {
  const { data } = await http.post<PipelineJobState>('/pipeline/run', params)
  return data
}

/** 轮询后台清洗任务状态 */
export async function fetchPipelineStatus(): Promise<PipelineJobState> {
  const { data } = await http.get<PipelineJobState>('/pipeline/status')
  return data
}

export async function fetchLastRun(): Promise<PipelineReport | null> {
  const { data } = await http.get<PipelineReport | Record<string, never>>('/pipeline/last-run')
  return 'run_time' in data ? (data as PipelineReport) : null
}

/** 流水线产物下载地址（train: 训练表 / merged: 合并表） */
export function exportUrl(kind: 'train' | 'merged'): string {
  const base = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''
  return `${base}/api/v1/datasets/export/${kind}`
}
