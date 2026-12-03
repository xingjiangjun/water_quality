<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import dayjs from 'dayjs'
import { formatBeijingTime } from '@/utils/time'
import { ElMessage, ElMessageBox, type UploadRequestOptions } from 'element-plus'
import { Delete, Download, Loading, UploadFilled, VideoPlay } from '@element-plus/icons-vue'
import StatCard from '@/components/common/StatCard.vue'
import {
  deleteDataFile,
  exportUrl,
  fetchDefaultCleaningRules,
  fetchLastRun,
  fetchPipelineStatus,
  listDataFiles,
  startPipeline,
  uploadDataFile
} from '@/api/datasets'
import type { DataFileInfo, PipelineReport, RangeRule } from '@/types/pipeline'

const CATEGORIES = [
  { key: 'chemical', title: '投药表 chemical', hint: 'pac2 泵流量、澄清池浊度' },
  { key: 'water_quality', title: '水质表 water_quality', hint: '原水浊度/pH、二期西出水浊度（标签）' },
  { key: 'flow', title: '流量表 flow', hint: '二期西池进水流量' },
  { key: 'temperature', title: '水温表 temperature', hint: '日级水温' },
  { key: '加药指标', title: '加药指标表', hint: '分时段 PAC 设定 kg/kt' }
]

const files = ref<DataFileInfo[]>([])
const report = ref<PipelineReport | null>(null)
const loadingFiles = ref(true)
const running = ref(false)
const progress = ref<{ index: number; title: string; detail: string } | null>(null)

const params = reactive({ lag_minutes: 48, concentration: 0.294, year: 2025 })
const rangeRules = ref<RangeRule[]>([])

// 轮询后台任务状态：切换页面/刷新后回到本页会自动续上正在运行的任务
let pollTimer: number | null = null

function stopPolling() {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

async function pollStatus() {
  const state = await fetchPipelineStatus()
  if (state.status === 'running') {
    running.value = true
    progress.value = state.progress
  } else if (state.status === 'done') {
    running.value = false
    progress.value = null
    stopPolling()
    if (state.report) {
      report.value = state.report
      await refreshFiles()
    }
  } else if (state.status === 'error') {
    running.value = false
    progress.value = null
    stopPolling()
    ElMessage.error(`清洗任务失败：${state.error}`)
  }
}

function startPolling() {
  stopPolling()
  pollTimer = window.setInterval(() => {
    pollStatus().catch(() => {})
  }, 1500)
}

onMounted(async () => {
  try {
    const [fileList, lastRun, defaultRules, status] = await Promise.all([
      listDataFiles(),
      fetchLastRun(),
      fetchDefaultCleaningRules(),
      fetchPipelineStatus()
    ])
    files.value = fileList
    // 上次运行用过的规则优先，便于在上次基础上微调
    rangeRules.value = lastRun?.params.range_rules?.length ? lastRun.params.range_rules : defaultRules
    report.value = lastRun
    // 若后台仍有任务在跑，自动续上进度（页面切走又切回的关键）
    if (status.status === 'running') {
      running.value = true
      progress.value = status.progress
      startPolling()
    }
  } finally {
    loadingFiles.value = false
  }
})

onBeforeUnmount(stopPolling)

const filesByCategory = computed(() => {
  const map: Record<string, DataFileInfo[]> = {}
  for (const f of files.value) {
    const key = f.category ?? 'unknown'
    ;(map[key] ??= []).push(f)
  }
  return map
})

const missingCategories = computed(() =>
  CATEGORIES.filter((c) => !(filesByCategory.value[c.key]?.length)).map((c) => c.title)
)

const currentStep = computed(() => {
  if (running.value) return 2
  if (report.value) return 3
  if (missingCategories.value.length === 0) return 1
  return 0
})

async function refreshFiles() {
  files.value = await listDataFiles()
}

async function handleUpload(options: UploadRequestOptions) {
  try {
    const info = await uploadDataFile(options.file)
    ElMessage.success(`已上传并识别为「${info.category_title}」`)
    await refreshFiles()
  } catch {
    // 错误已由 http 拦截器统一提示
  }
}

async function handleDelete(file: DataFileInfo) {
  try {
    await ElMessageBox.confirm(
      `确定删除数据文件「${file.name}」？${file.source === 'manual' ? '该文件位于 data_samples 目录，删除后无法从页面恢复。' : ''}`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    await deleteDataFile(file.file_id)
    ElMessage.success(`已删除 ${file.name}`)
    await refreshFiles()
  } catch {
    // 错误已由 http 拦截器统一提示
  }
}

async function run() {
  try {
    const state = await startPipeline({ ...params, range_rules: rangeRules.value })
    running.value = true
    progress.value = state.progress
    ElMessage.success('清洗任务已在后台启动，可自由切换页面，完成后自动显示结果')
    startPolling()
  } catch {
    // 错误已由 http 拦截器统一提示
  }
}

async function resetRules() {
  rangeRules.value = await fetchDefaultCleaningRules()
  ElMessage.info('已恢复默认清洗规则')
}

function download(kind: 'train' | 'merged') {
  window.open(exportUrl(kind), '_blank')
}

function formatSize(bytes: number) {
  return bytes > 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.round(bytes / 1024)} KB`
}

function formatRange(file: DataFileInfo) {
  if (!file.start || !file.end) return ''
  return `${formatBeijingTime(file.start, 'YYYY-MM-DD HH:mm')} ~ ${formatBeijingTime(file.end, 'MM-DD HH:mm')}`
}

const statCards = computed(() => {
  const s = report.value?.stats
  if (!s) return []
  const rangeTotal = Object.values(s.cleaning.range_removed ?? {}).reduce((a, b) => a + b, 0)
  const lc = s.label_cleaning
  const trainHint = lc
    ? `t + ${report.value?.params.lag_minutes} min 对齐；标签侧清洗剔除 ${lc.total_removed}（无效 ${lc.invalid_removed} / 区间外 ${lc.range_removed} / 卡值 ${lc.stuck_removed}）`
    : `t + ${report.value?.params.lag_minutes} min 滞后对齐后`
  return [
    { label: '合并数据行数', value: s.merged_rows.toLocaleString(), unit: '行', hint: `${dayjs(s.merged_start).format('M.D HH:mm')} ~ ${dayjs(s.merged_end).format('M.D HH:mm')}`, accent: '#22d3ee' },
    { label: '训练样本数', value: s.train_rows.toLocaleString(), unit: '行', hint: trainHint, accent: '#4ade80' },
    { label: '清洗剔除', value: s.cleaning.total_removed, unit: '行', hint: `零值 ${s.cleaning.zero_removed} / 区间外 ${rangeTotal} / 卡值 ${s.cleaning.stuck_removed}`, accent: '#f97316' },
    { label: '折算投药指标', value: `${s.dosage_p10}~${s.dosage_p90}`, unit: 'kg/kt', hint: `均值 ${s.dosage_mean}（P10 ~ P90）`, accent: '#a78bfa' }
  ]
})
</script>

<template>
  <div>
    <el-steps :active="currentStep" align-center finish-status="success" class="pipeline-steps">
      <el-step title="上传数据文件" description="5 类 xlsx 齐全" />
      <el-step title="配置参数" description="滞后/浓度/年份" />
      <el-step title="运行清洗对齐" description="合并·清洗·t+48 对齐" />
      <el-step title="导出结果" description="训练表 CSV" />
    </el-steps>

    <el-row :gutter="16">
      <!-- 左：文件管理 -->
      <el-col :span="11">
        <div class="glass-card is-static section-card" v-loading="loadingFiles">
          <h3 class="card-title">数据文件管理</h3>

          <el-upload
            drag
            :show-file-list="false"
            accept=".xlsx,.csv"
            :http-request="handleUpload"
            class="file-upload"
          >
            <el-icon class="upload-icon" :size="36"><UploadFilled /></el-icon>
            <div class="el-upload__text">拖拽 xlsx / csv 到此处，或<em>点击上传</em></div>
            <div class="upload-tip">
              文件名需包含类别关键字：chemical / water_quality / flow / temperature / 加药指标；
              合并水质流量表（含 tagd_yszd 等列）按内容自动识别，文件名无需含关键字
            </div>
          </el-upload>

          <el-alert
            v-if="missingCategories.length"
            type="warning"
            :closable="false"
            show-icon
            :title="`缺少：${missingCategories.join('、')}`"
            class="missing-alert"
          />

          <div v-for="cat in CATEGORIES" :key="cat.key" class="category-block">
            <div class="category-head">
              <span class="category-title">{{ cat.title }}</span>
              <span class="category-hint">{{ cat.hint }}</span>
              <el-tag size="small" :type="filesByCategory[cat.key]?.length ? 'success' : 'info'" effect="plain">
                {{ filesByCategory[cat.key]?.length ?? 0 }} 个文件
              </el-tag>
            </div>
            <div v-for="file in filesByCategory[cat.key] ?? []" :key="file.file_id" class="file-row">
              <div class="file-main">
                <span class="file-name">{{ file.name }}</span>
                <el-tag size="small" effect="plain" :type="file.source === 'upload' ? 'primary' : 'info'">
                  {{ file.source === 'upload' ? '上传' : '手动' }}
                </el-tag>
              </div>
              <div class="file-meta">
                <template v-if="file.parse_error">
                  <el-tag size="small" type="danger" effect="plain">解析失败</el-tag>
                </template>
                <template v-else>
                  {{ file.rows?.toLocaleString() }} 行
                  <span v-if="file.start" class="file-range">· {{ formatRange(file) }}</span>
                  · {{ formatSize(file.size_bytes) }}
                </template>
                <el-button
                  type="danger"
                  link
                  size="small"
                  :icon="Delete"
                  @click="handleDelete(file)"
                />
              </div>
            </div>
          </div>
        </div>
      </el-col>

      <!-- 右：参数 + 运行 + 结果 -->
      <el-col :span="13">
        <div class="glass-card is-static section-card">
          <h3 class="card-title">清洗与对齐参数</h3>
          <el-form :model="params" inline class="params-form">
            <el-form-item label="滞后时间">
              <el-input-number v-model="params.lag_minutes" :min="1" :max="240">
                <template #suffix>min</template>
              </el-input-number>
            </el-form-item>
            <el-form-item label="PAC 浓度">
              <el-input-number v-model="params.concentration" :min="0.01" :max="2" :step="0.001" :precision="3">
                <template #suffix>kg/L</template>
              </el-input-number>
            </el-form-item>
            <el-form-item label="指标年份">
              <el-input-number v-model="params.year" :min="2020" :max="2100" :step="1" />
            </el-form-item>
          </el-form>
          <el-divider content-position="left">
            区间清洗规则
            <el-button link type="primary" size="small" class="reset-rules" @click="resetRules">恢复默认</el-button>
          </el-divider>
          <div class="rules-list">
            <div v-for="rule in rangeRules" :key="rule.field" class="rule-row" :class="{ 'is-disabled': !rule.enabled }">
              <el-switch v-model="rule.enabled" size="small" />
              <span class="rule-label">{{ rule.label }}<span v-if="rule.unit" class="rule-unit">（{{ rule.unit }}）</span></span>
              <el-input-number
                v-model="rule.min"
                :disabled="!rule.enabled"
                :step="0.1"
                size="small"
                controls-position="right"
                class="rule-input"
                placeholder="下限"
              />
              <span class="rule-tilde">~</span>
              <el-input-number
                v-model="rule.max"
                :disabled="!rule.enabled"
                :step="0.1"
                size="small"
                controls-position="right"
                class="rule-input"
                placeholder="上限"
              />
            </div>
          </div>

          <el-button
            type="primary"
            size="large"
            :icon="VideoPlay"
            :loading="running"
            :disabled="missingCategories.length > 0 || running"
            style="width: 100%"
            @click="run"
          >
            {{ running ? '后台清洗中…' : '运行数据清洗流水线' }}
          </el-button>
          <div v-if="running && progress" class="progress-banner">
            <el-icon class="is-loading"><Loading /></el-icon>
            正在执行：{{ progress.title }}
            <span v-if="progress.detail" class="progress-detail">— {{ progress.detail }}</span>
          </div>
          <div class="run-note">
            清洗任务在后端独立运行，可自由切换页面或刷新，完成后回到本页自动显示结果。
            内置默认规则：零值剔除、卡值剔除（浊度连续 30 分钟不变）；区间规则可调可开关。
          </div>
        </div>

        <template v-if="report">
          <el-alert
            v-for="warning in report.warnings ?? []"
            :key="warning"
            type="warning"
            :closable="false"
            show-icon
            :title="warning"
            class="overlap-alert"
          />
          <div class="stat-grid">
            <StatCard v-for="card in statCards" :key="card.label" v-bind="card" />
          </div>

          <div class="glass-card is-static section-card">
            <h3 class="card-title">
              运行日志
              <span class="run-time">{{ dayjs(report.run_time).format('YYYY-MM-DD HH:mm:ss') }}</span>
            </h3>
            <el-timeline class="run-log">
              <el-timeline-item v-for="step in report.steps" :key="step.title" type="success" :hollow="true">
                <span class="log-title">{{ step.title }}</span>
                <div class="log-detail">{{ step.detail }}</div>
              </el-timeline-item>
            </el-timeline>
            <div class="download-row">
              <el-button type="success" :icon="Download" @click="download('train')">下载训练表 CSV</el-button>
              <el-button :icon="Download" @click="download('merged')">下载分钟级合并表 CSV</el-button>
            </div>
          </div>
        </template>

        <el-empty v-else description="尚未运行流水线，确认左侧文件齐全后点击运行" class="glass-card is-static empty-card" />
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.pipeline-steps {
  margin-bottom: 20px;
}

.section-card {
  padding: 18px 20px;
  margin-bottom: 16px;
}

.file-upload :deep(.el-upload-dragger) {
  padding: 18px 0;
}

.upload-icon {
  color: var(--wq-cyan);
}

.upload-tip {
  font-size: 11px;
  color: var(--wq-text-secondary);
  margin-top: 4px;
}

.missing-alert {
  margin: 12px 0 4px;
}

.category-block {
  margin-top: 14px;
  padding-bottom: 10px;
  border-bottom: 1px dashed var(--wq-border);
}

.category-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.category-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--wq-cyan);
}

.category-hint {
  flex: 1;
  font-size: 11px;
  color: var(--wq-text-secondary);
}

.file-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 8px;
  padding: 8px 10px;
  border-radius: 8px;
  background: rgba(13, 30, 58, 0.5);
}

.file-main {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.file-name {
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.file-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--wq-text-secondary);
  white-space: nowrap;
}

.file-range {
  color: var(--wq-text-secondary);
}

.params-form {
  margin-bottom: 4px;
}

.reset-rules {
  margin-left: 8px;
}

.rules-list {
  margin-bottom: 14px;
}

.rule-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 8px;
  border-radius: 6px;
}

.rule-row:hover {
  background: rgba(13, 30, 58, 0.5);
}

.rule-row.is-disabled .rule-label {
  color: var(--wq-text-secondary);
  text-decoration: line-through;
}

.rule-label {
  width: 150px;
  font-size: 13px;
}

.rule-unit {
  font-size: 11px;
  color: var(--wq-text-secondary);
}

.rule-input {
  width: 130px;
}

.rule-tilde {
  color: var(--wq-text-secondary);
}

.progress-banner {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  padding: 8px 12px;
  border-radius: 8px;
  background: rgba(34, 211, 238, 0.08);
  border: 1px solid var(--wq-border-strong);
  font-size: 12px;
  color: var(--wq-cyan);
}

.progress-detail {
  color: var(--wq-text-secondary);
}

.run-note {
  margin-top: 10px;
  font-size: 11px;
  color: var(--wq-text-secondary);
}

.overlap-alert {
  margin-bottom: 12px;
  border: 1px solid rgba(230, 162, 60, 0.35);
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  margin-bottom: 16px;
}

.run-time {
  font-size: 12px;
  font-weight: 400;
  color: var(--wq-text-secondary);
  margin-left: 8px;
}

.log-title {
  font-size: 13px;
  font-weight: 600;
}

.log-detail {
  font-size: 12px;
  color: var(--wq-text-secondary);
  margin-top: 2px;
}

.download-row {
  display: flex;
  gap: 10px;
  margin-top: 6px;
}

.empty-card {
  padding: 50px 0;
  width: 100%;
}
</style>
