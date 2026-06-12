/** 矾花视频信息 */
export interface VideoInfo {
  video_id: string
  name: string
  source: 'manual' | 'upload'
  size_bytes: number
  duration_seconds: number
  width: number | null
  height: number | null
  fps: number
  uploaded_at: string
  /** 从文件名解析出的起始时间（如 video_20250908_222010） */
  guessed_start_time: string | null
  frame_count: number
  start_time: string | null
  interval_seconds: number | null
  camera_id: string | null
}

/** 抽帧元数据：帧时刻 τ 对应 τ + 24 min 的出水浊度标签 */
export interface FrameInfo {
  image_id: string
  image_time: string
  target_time: string
  file_name: string
  video_id: string
  camera_id: string | null
}

export interface ExtractFramesResult {
  video_id: string
  frame_count: number
  frames: FrameInfo[]
}
