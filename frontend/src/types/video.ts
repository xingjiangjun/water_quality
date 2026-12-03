/** 矾花视频信息 */
export interface VideoInfo {
  video_id: string
  name: string
  /** manual: 手动拷入 / upload: 网页上传 / server: 服务器批量抽帧 / ingest: 远程抽帧上传 / script: 命令行脚本 / offline_frame_bundle: 现场离线数据包 */
  source: 'manual' | 'upload' | 'server' | 'ingest' | 'script' | 'offline_frame_bundle'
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
  /** 原片已删除（仅保留抽帧） */
  file_deleted?: boolean
  /** 质量筛查时间与合格帧数 */
  screened_at?: string | null
  passed_count?: number | null
}

/** 抽帧元数据：帧时刻 τ 对应 τ + 24 min 的出水浊度标签 */
export interface FrameInfo {
  image_id: string
  image_time: string
  target_time: string
  file_name: string
  video_id: string
  camera_id: string | null
  /** 质量筛查结果（未筛查时为空） */
  quality_label?: string
  quality_passed?: boolean
  quality_score?: number
  sharpness?: number
  brightness_mean?: number
  overexposure_ratio?: number
}

export interface ScreenFramesResult {
  video_id: string
  total: number
  passed: number
  label_counts: Record<string, number>
  frames: FrameInfo[]
}

export interface ExtractFramesResult {
  video_id: string
  frame_count: number
  frames: FrameInfo[]
}
