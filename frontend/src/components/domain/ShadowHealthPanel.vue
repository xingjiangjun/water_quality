<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import http from '@/api/http'
import { formatBeijingTime } from '@/utils/time'

type Mode = 'real' | 'replay' | 'simulation'
interface Job {
  id: string; task: string; scope: string; state: string; attempts: number
  sample_time: string; target_time: string; updated_at: string; error?: string
  result?: { predicted_turbidity?: number | null; prediction_status?: string; model_name?: string; execution_mode?: string; executed_at?: string; reason?: string; input_snapshot?: unknown }
  observation?: { event_time: string; values: { value?: number } } | null
  observed_turbidity?: number | null
}
interface Health {
  jobs: { mode: string; state: string; count: number }[]
  worker?: { heartbeat: string; status: string } | null
  sources: { scope: string; kind: string; last_event_time: string; last_received_at: string; count: number }[]
  free_disk_bytes: number
  rules_version: string
}
const mode = ref<Mode>('real')
const state = ref('')
const page = ref(1)
const jobs = ref<Job[]>([])
const total = ref(0)
const health = ref<Health | null>(null)
const loading = ref(false)
const error = ref('')
const backingUp = ref(false)
let timer = 0
let generation = 0
const states: Record<string, string> = { pending: '等待 / 重试中', running: '执行中', done: '已完成', failed: '失败，需检查' }
const statuses: Record<string, string> = { ok: '有效预测', invalid_image: '图片不合格', missing_input: '输入不足', model_unavailable: '模型不可用', failed: '计算失败' }
const tasks: Record<string, string> = { turbidity_prediction: '水质预测', floc_assessment: '图像评估', multimodal: '多模态预测' }
const workerStatus = computed(() => {
  const worker = health.value?.worker
  if (!worker) return '尚无运行心跳'
  if (worker.status !== 'running') return '已停止'
  return Date.now() - Date.parse(worker.heartbeat) > 120000 ? '心跳延迟，请检查' : '运行中'
})
const queueCount = computed(() => health.value?.jobs.filter(j => j.mode === mode.value && ['pending', 'running'].includes(j.state)).reduce((n, j) => n + j.count, 0) ?? 0)
const sources = computed(() => health.value?.sources.filter(s => s.scope.startsWith(mode.value + ':')) ?? [])
function number(value?: number | null) { return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(3) : '—' }
async function refresh() {
  const request = ++generation
  loading.value = true
  try {
    const [h, j] = await Promise.all([
      http.get<Health>('/shadow/status'),
      http.get<{ items: Job[]; total: number }>('/shadow/jobs', { params: { mode: mode.value, page: page.value, page_size: 20, state: state.value || undefined } })
    ])
    if (request !== generation) return
    health.value = h.data; jobs.value = j.data.items; total.value = j.data.total; error.value = ''
  } catch {
    if (request === generation) error.value = '监控刷新失败，下方可能是上次结果，请检查服务连接。'
  } finally { if (request === generation) loading.value = false }
}
async function retry(job: Job) {
  await http.post(`/shadow/jobs/${job.id}/retry`)
  ElMessage.success('已排入重试队列，原始输入和历史尝试仍保留')
  await refresh()
}
function download() {
  // Let the browser stream to disk instead of retaining the whole export in JS memory.
  const base = String(http.defaults.baseURL || '/api/v1').replace(/\/$/, '')
  const link = document.createElement('a')
  link.href = `${base}/shadow/export?mode=${encodeURIComponent(mode.value)}`
  link.download = `shadow-${mode.value}.jsonl`
  link.click()
}
async function backup() {
  backingUp.value = true
  try {
    const { data } = await http.post<{ path: string; images: number }>('/shadow/backup', undefined, { timeout: 300000 })
    ElMessage.success({ message: `数据库及 ${data.images} 张归档照片已备份到服务器：${data.path}`, duration: 10000 })
  } finally { backingUp.value = false }
}
watch([mode, state], () => { page.value = 1; void refresh() })
watch(page, () => { void refresh() })
onMounted(() => { void refresh(); timer = window.setInterval(() => { if (!document.hidden) void refresh() }, 10000) })
onBeforeUnmount(() => { clearInterval(timer); generation++ })
</script>

<template>
  <div class="glass-card shadow-panel">
    <h3>影子任务与采集健康</h3>
    <el-alert type="info" :closable="false" title="这是新的持久化影子队列：真实接口与照片扫描器待现场对接。旧模拟器的记录仍在原页面，不会自动当作真实训练数据。" />
    <el-alert v-if="error" type="error" :closable="false" :title="error" />
    <div class="toolbar">
      <el-select v-model="mode" style="width: 130px"><el-option label="真实数据" value="real" /><el-option label="历史回放" value="replay" /><el-option label="模拟测试" value="simulation" /></el-select>
      <el-select v-model="state" clearable placeholder="全部任务状态" style="width: 160px"><el-option v-for="(label, key) in states" :key="key" :label="label" :value="key" /></el-select>
      <el-button :loading="loading" @click="refresh">刷新</el-button>
      <el-button @click="download">导出当前模式已完成记录</el-button>
      <el-button :loading="backingUp" @click="backup">备份数据库与全部归档照片</el-button>
    </div>
    <p>后台进程：{{ workerStatus }} ｜ 排队 / 执行：{{ queueCount }} ｜ 可用磁盘：{{ ((health?.free_disk_bytes ?? 0) / 1024 ** 3).toFixed(1) }} GB</p>
    <p class="hint">规则：{{ health?.rules_version ?? '—' }}。补算只留档，不发历史预警；模拟和回放不触发真实预警。失败任务可重试，有效预测不覆盖。</p>
    <el-table :data="jobs" row-key="id" table-layout="fixed" v-loading="loading">
      <el-table-column type="expand" width="45"><template #default="{ row }">
        <div class="detail"><p>任务：{{ row.id }} ｜ 数据范围：{{ row.scope }}</p>
          <p>执行时间：{{ formatBeijingTime(row.result?.executed_at) }} ｜ 模型：{{ row.result?.model_name ?? '—' }}</p>
          <p>原因：{{ row.result?.reason ?? row.error ?? '—' }}</p>
          <pre>{{ JSON.stringify(row.result?.input_snapshot ?? {}, null, 2) }}</pre>
        </div>
      </template></el-table-column>
      <el-table-column label="模型任务" width="110"><template #default="{ row }">{{ tasks[row.task] ?? row.task }}</template></el-table-column>
      <el-table-column label="目标出水时间" width="175"><template #default="{ row }">{{ formatBeijingTime(row.target_time) }}</template></el-table-column>
      <el-table-column label="任务状态" width="145"><template #default="{ row }">{{ states[row.state] }}（{{ row.attempts }} 次）</template></el-table-column>
      <el-table-column label="结果状态" min-width="135"><template #default="{ row }">{{ statuses[row.result?.prediction_status] ?? '等待计算' }}<el-tag v-if="row.result?.execution_mode === 'backfill'" size="small" type="info">补算</el-tag></template></el-table-column>
      <el-table-column label="预测 NTU" width="100"><template #default="{ row }">{{ number(row.result?.predicted_turbidity) }}</template></el-table-column>
      <el-table-column label="实测 NTU" width="100"><template #default="{ row }">{{ number(row.observed_turbidity) }}</template></el-table-column>
      <el-table-column label="操作" width="85"><template #default="{ row }"><el-button v-if="['pending', 'failed'].includes(row.state)" link type="primary" @click="retry(row)">重试</el-button></template></el-table-column>
    </el-table>
    <el-pagination v-model:current-page="page" :total="total" :page-size="20" layout="total, prev, pager, next" />
    <h4>各数据流最近接收时间</h4>
    <el-table :data="sources" table-layout="fixed">
      <el-table-column prop="scope" label="数据范围" show-overflow-tooltip />
      <el-table-column prop="kind" label="类型" width="90" />
      <el-table-column label="最新采集时间"><template #default="{ row }">{{ formatBeijingTime(row.last_event_time) }}</template></el-table-column>
      <el-table-column label="最新接收时间"><template #default="{ row }">{{ formatBeijingTime(row.last_received_at) }}</template></el-table-column>
      <el-table-column prop="count" label="累计原始记录" width="120" />
    </el-table>
  </div>
</template>

<style scoped>
.shadow-panel { padding: 22px; margin-bottom: 20px; }
.toolbar { display: flex; gap: 10px; flex-wrap: wrap; margin: 18px 0; }
.hint { color: var(--el-text-color-secondary); font-size: 13px; }
.detail { padding: 12px 22px; overflow-wrap: anywhere; }
.detail pre { white-space: pre-wrap; overflow-wrap: anywhere; max-height: 360px; overflow-y: auto; }
.el-pagination { margin-top: 16px; }
</style>
