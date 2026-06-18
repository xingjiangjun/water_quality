/** 原始数据文件信息（data_samples 手动放置 / 网页上传） */
export interface DataFileInfo {
  file_id: string
  name: string
  source: 'manual' | 'upload'
  category: string | null
  category_title: string
  size_bytes: number
  rows: number | null
  start: string | null
  end: string | null
  parse_error: string | null
}

export interface PipelineStep {
  title: string
  detail: string
}

/** 单字段区间清洗规则：超出 [min, max] 的行被剔除 */
export interface RangeRule {
  field: string
  label: string
  unit: string
  min: number | null
  max: number | null
  enabled: boolean
}

export interface PipelineCleaningStats {
  zero_removed: number
  range_removed: Record<string, number>
  stuck_removed: number
  total_removed: number
}

/** 标签侧 effluent_turbidity 单独清洗统计（t+48 标签） */
export interface PipelineLabelCleaningStats {
  invalid_removed: number
  range_removed: number
  stuck_removed: number
  total_removed: number
}

export interface PipelineReport {
  run_time: string
  params: { lag_minutes: number; concentration: number; year: number; range_rules?: RangeRule[] }
  steps: PipelineStep[]
  stats: {
    merged_rows: number
    merged_start: string
    merged_end: string
    train_rows: number
    cleaning: PipelineCleaningStats
    label_cleaning?: PipelineLabelCleaningStats
    dosage_mean: number
    dosage_p10: number
    dosage_p90: number
  }
  warnings?: string[]
  files_used: { name: string; category: string; rows: number | null }[]
  outputs: { merged: string; train: string }
}

export interface PipelineRunParams {
  lag_minutes: number
  concentration: number
  year: number
  range_rules: RangeRule[]
}

export interface PipelineJobState {
  status: 'idle' | 'running' | 'done' | 'error'
  started_at: string | null
  finished_at: string | null
  progress: { index: number; title: string; detail: string } | null
  report: PipelineReport | null
  error: string | null
}
