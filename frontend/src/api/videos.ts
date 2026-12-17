import http from './http'
import type { ExtractFramesResult, FrameInfo, ScreenFramesResult, VideoInfo } from '@/types/video'

export async function listVideos(): Promise<VideoInfo[]> {
  const { data } = await http.get<VideoInfo[]>('/videos')
  return data
}

export async function uploadVideo(
  file: File,
  onProgress?: (percent: number) => void
): Promise<VideoInfo> {
  const formData = new FormData()
  formData.append('file', file)
  const { data } = await http.post<VideoInfo>('/videos', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 60 * 60 * 1000, // GB 级视频上传可能较慢
    onUploadProgress: (event) => {
      if (onProgress && event.total) {
        onProgress(Math.round((event.loaded / event.total) * 100))
      }
    }
  })
  return data
}

export async function deleteVideo(videoId: string): Promise<void> {
  await http.delete(`/videos/${videoId}`)
}

/** 仅删除原片腾空间，保留抽帧 */
export async function deleteVideoFileOnly(videoId: string): Promise<void> {
  await http.delete(`/videos/${videoId}/file`)
}

export async function screenFrames(videoId: string): Promise<ScreenFramesResult> {
  const { data } = await http.post<ScreenFramesResult>(`/videos/${videoId}/screen-frames`, null, {
    timeout: 10 * 60 * 1000
  })
  return data
}

export async function extractFrames(
  videoId: string,
  params: { start_time: string; interval_seconds: number; camera_id?: string | null }
): Promise<ExtractFramesResult> {
  const { data } = await http.post<ExtractFramesResult>(`/videos/${videoId}/extract-frames`, params, {
    timeout: 15 * 60 * 1000
  })
  return data
}

export async function listFrames(videoId: string): Promise<FrameInfo[]> {
  const { data } = await http.get<FrameInfo[]>(`/videos/${videoId}/frames`)
  return data
}

// ===== 服务器端批量抽帧（硬盘插服务器，网页触发） =====

export interface BrowseResult {
  path: string
  parent: string | null
  dirs: { name: string; path: string; video_count: number }[]
  video_count: number
  is_root_list?: boolean
}

export async function browseDir(path = ''): Promise<BrowseResult> {
  const { data } = await http.get<BrowseResult>('/videos/browse', { params: { path } })
  return data
}

export interface BatchExtractState {
  status: 'idle' | 'running' | 'done' | 'error'
  started_at: string | null
  finished_at: string | null
  progress: { current: number; total: number; message: string } | null
  summary: { total: number; extracted: number; skipped: number; frames: number } | null
  error: string | null
}

export async function startBatchExtract(params: {
  source: string
  interval_seconds: number
  time_offset: number
  camera_id?: string | null
  screen: boolean
}): Promise<BatchExtractState> {
  const { data } = await http.post<BatchExtractState>('/videos/batch-extract', params)
  return data
}

export async function fetchBatchExtractStatus(): Promise<BatchExtractState> {
  const { data } = await http.get<BatchExtractState>('/videos/batch-extract/status')
  return data
}

/** 帧图片预览地址 */
export function frameUrl(videoId: string, fileName: string): string {
  const base = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''
  return `${base}/api/v1/videos/${videoId}/frames/${fileName}`
}

// ===== 图像特征流水线（特征提取 + 滞后对齐 → train_image_forward） =====

export interface ImagePipelineReport {
  run_time: string
  stats: {
    total_frames: number
    screening_removed: number
    screening_breakdown: Record<string, number>
    passed_frames: number
    extracted_features: number
    unlabeled: number
    multimodal_rows?: number
    labeled_samples: number
    train_rows: number
    label_start: string | null
    label_end: string | null
    turbidity_mean: number | null
  }
  feature_columns: string[]
  output: string
}

export interface ImagePipelineJobState {
  status: 'idle' | 'running' | 'done' | 'error'
  started_at: string | null
  finished_at: string | null
  progress: { current: number; total: number; message: string } | null
  report: ImagePipelineReport | null
  error: string | null
}

export async function runImagePipeline(): Promise<ImagePipelineJobState> {
  const { data } = await http.post<ImagePipelineJobState>('/image-pipeline/run')
  return data
}

export async function fetchImagePipelineStatus(): Promise<ImagePipelineJobState> {
  const { data } = await http.get<ImagePipelineJobState>('/image-pipeline/status')
  return data
}

export async function fetchImagePipelineLastRun(): Promise<ImagePipelineReport | null> {
  const { data } = await http.get<ImagePipelineReport | Record<string, never>>('/image-pipeline/last-run')
  return 'run_time' in data ? (data as ImagePipelineReport) : null
}

/** train_image_forward.csv 下载地址 */
export function imageDatasetUrl(): string {
  const base = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''
  return `${base}/api/v1/datasets/export/image`
}
