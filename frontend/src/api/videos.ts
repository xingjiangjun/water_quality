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

/** 帧图片预览地址 */
export function frameUrl(videoId: string, fileName: string): string {
  const base = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''
  return `${base}/api/v1/videos/${videoId}/frames/${fileName}`
}
