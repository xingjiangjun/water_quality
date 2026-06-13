import http from './http'
import type {
  AlgorithmInfo,
  DatasetInfo,
  Experiment,
  FeatureCatalogItem,
  TrainRequest
} from '@/types/training'

export async function fetchAlgorithms(): Promise<AlgorithmInfo[]> {
  const { data } = await http.get<AlgorithmInfo[]>('/training/algorithms')
  return data
}

export async function fetchTrainingDatasets(): Promise<{
  datasets: DatasetInfo[]
  feature_catalog: FeatureCatalogItem[]
}> {
  const { data } = await http.get('/training/datasets')
  return data
}

export async function runExperiment(payload: TrainRequest): Promise<Experiment> {
  const { data } = await http.post<Experiment>('/training/experiments', payload, { timeout: 10 * 60 * 1000 })
  return data
}

export async function fetchExperiments(): Promise<{
  experiments: Experiment[]
  active_experiment_id: string | null
}> {
  const { data } = await http.get('/training/experiments')
  return data
}

export async function fetchExperiment(id: string): Promise<Experiment> {
  const { data } = await http.get<Experiment>(`/training/experiments/${id}`)
  return data
}

export async function deleteExperiment(id: string): Promise<void> {
  await http.delete(`/training/experiments/${id}`)
}

export async function activateExperiment(id: string): Promise<void> {
  await http.post(`/training/experiments/${id}/activate`)
}

export async function deactivateModel(): Promise<void> {
  await http.post('/training/deactivate')
}
