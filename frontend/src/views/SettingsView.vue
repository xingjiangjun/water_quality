<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, type TableInstance } from 'element-plus'
import { formatBeijingTime } from '@/utils/time'
import PageHeader from '@/components/common/PageHeader.vue'
import LagFlowDiagram from '@/components/common/LagFlowDiagram.vue'
import ShadowHealthPanel from '@/components/domain/ShadowHealthPanel.vue'
import { useAppStore } from '@/stores/app'
import {
  fetchRuntimeAlarms,
  fetchRuntimeActions,
  type RuntimeHumanAction,
  fetchRuntimeConfig,
  fetchRuntimeCycles,
  resolveRuntimeAlarm,
  updateRuntimeConfig,
  controlSimulation,
  fetchSimulationStatus,
  startContinuousSimulation,
  fetchRuntimePredictions,
  fetchRuntimeSourceStatus,
  checkRuntimeSource,
  fetchRuntimeStorageStatus,
  backupRuntimeStorage,
  type RuntimeAlarm,
  type RuntimeConfig,
  type RuntimeCycle,
  type RuntimePrediction,
  type RuntimeSourceStatus,
  type RuntimeStorageStatus,
  type SimulationStatus
} from '@/api/runtime'


const appStore = useAppStore()
const route = useRoute()
const s = appStore.settings
const loading = ref(false)
const saving = ref(false)
const alarms = ref<RuntimeAlarm[]>([])
const alarmTableRef = ref<TableInstance>()
const sourceStatus = ref<{ water: RuntimeSourceStatus; image: RuntimeSourceStatus } | null>(null)
const sourceChecking = ref<'water' | 'image' | null>(null)
const storageStatus = ref<RuntimeStorageStatus | null>(null)
const storageBackingUp = ref(false)
const alarmFilter = ref<'all' | 'active' | 'resolved'>('active')
const alarmSearchInput = ref('')
const alarmQuery = ref('')
const alarmPage = ref(1)
const alarmPageSize = 20
const alarmTotal = ref(0)
const humanActions = ref<RuntimeHumanAction[]>([])
const actionPage = ref(1)
const actionTotal = ref(0)
const actionPageSize = 20
const alarmCounts = reactive({ all: 0, active: 0, resolved: 0 })
const cycles = ref<RuntimeCycle[]>([])
const cycleTotal = ref(0)
const cyclePage = ref(1)
const cyclePageSize = 20
const predictions = ref<RuntimePrediction[]>([])
const predictionTotal = ref(0)
const predictionPage = ref(1)
const predictionPageSize = 20
const activeTab = ref<'overview' | 'realtime' | 'alarms' | 'simulation' | 'config' | 'health'>('overview')
const simulationStatus = ref<SimulationStatus>({ status: 'idle', processed_minutes: 0, duration_minutes: 0, message: '尚未启动', progress_percent: 0 })
const simulationForm = reactive({ duration_minutes: 120, step_interval_ms: 100, force_alarm_enabled: false, force_alarm_every_minutes: 60, auto_human_action: true, mode: 'synthetic' as 'synthetic' | 'replay', input_path: 'storage/processed/merged_sensor.csv' })
let simulationTimer = 0
let lastCycleRefreshMinute = -1
const resolutionVisible = ref(false)
const resolutionSubmitting = ref(false)
const selectedAlarm = ref<RuntimeAlarm | null>(null)
const resolutionForm = reactive({ operator_name: '', actual_dosage_kg_per_kt: 0, note: '', actual_applied_at: '', time_unknown: false, adjusted: false })
const runtime = reactive<RuntimeConfig>({
  pac_concentration_kg_per_l: 0.294,
  default_dosing_index_kg_per_kt: 35,
  alarm_low_turbidity: 0.1,
  alarm_high_turbidity: 0.3,
  alarm_consecutive_count: 1,
  missing_sensor_minutes: 5,
  missing_image_minutes: 15,
  prediction_interval_minutes: 5,
  shadow_primary_task: 'turbidity_prediction',
  image_lag_minutes: 24,
  effluent_lag_minutes: 48,
  water_source: { enabled: false },
  image_source: { enabled: false, type: 'folder' }
})

const activeAlarmCount = computed(() => alarmCounts.active)
const resolvedAlarmCount = computed(() => alarmCounts.resolved)
const latestPrediction = computed(() => predictions.value[0] ?? null)
const latestAlarm = computed(() => alarms.value.find(a => a.status === 'active') ?? alarms.value[0] ?? null)
const latestCycle = computed(() => cycles.value[0] ?? null)

function applyTabQuery(value: unknown) {
  const tab = Array.isArray(value) ? value[0] : value
  if (tab === 'overview' || tab === 'realtime' || tab === 'alarms' || tab === 'simulation' || tab === 'config' || tab === 'health') {
    activeTab.value = tab
  }
}

watch(() => route.query.tab, applyTabQuery, { immediate: true })
watch(alarmFilter, () => {
  alarmPage.value = 1
  loadAlarms()
})

async function loadAlarms() {
  const data = await fetchRuntimeAlarms(false, {
    status: alarmFilter.value,
    query: alarmQuery.value,
    page: alarmPage.value,
    pageSize: alarmPageSize
  })
  if (!data.items.length && data.total > 0 && alarmPage.value > 1) {
    alarmPage.value -= 1
    await loadAlarms()
    return
  }
  alarms.value = data.items
  alarmTotal.value = data.total
  Object.assign(alarmCounts, data.counts)
}

function searchAlarms() {
  alarmQuery.value = alarmSearchInput.value.trim()
  alarmPage.value = 1
  loadAlarms()
}

function resetAlarmSearch() {
  alarmSearchInput.value = ''
  alarmQuery.value = ''
  alarmPage.value = 1
  loadAlarms()
}

function changeAlarmPage(page: number) {
  alarmPage.value = page
  loadAlarms()
}

function toggleAlarmDetail(row: RuntimeAlarm) {
  alarmTableRef.value?.toggleRowExpansion(row)
}

async function loadRuntime() {
  loading.value = true
  try {
    Object.assign(runtime, await fetchRuntimeConfig())
    const [alarmData, cycleData, predictionData, sourceData, storageData] = await Promise.all([fetchRuntimeAlarms(false, { status: alarmFilter.value, query: alarmQuery.value, page: alarmPage.value, pageSize: alarmPageSize }), fetchRuntimeCycles(cyclePage.value, cyclePageSize), fetchRuntimePredictions(predictionPage.value, predictionPageSize), fetchRuntimeSourceStatus(), fetchRuntimeStorageStatus()])
    alarms.value = alarmData.items
    alarmTotal.value = alarmData.total
    Object.assign(alarmCounts, alarmData.counts)
    cycles.value = cycleData.items
    cycleTotal.value = cycleData.total
    predictions.value = predictionData.items
    predictionTotal.value = predictionData.total
    sourceStatus.value = sourceData
    storageStatus.value = storageData
    await loadActions()
  } finally {
    loading.value = false
  }
}

async function loadActions(page = actionPage.value) {
  actionPage.value = page
  const data = await fetchRuntimeActions(page, actionPageSize)
  humanActions.value = data.items
  actionTotal.value = data.total
}

function actionStatus(value: RuntimeHumanAction['association_status']) {
  return { missing_application_time: '缺少生效时间', awaiting_measurement: '等待对应实测', observed: '已关联实测' }[value]
}

function formatBytes(bytes?: number) {
  if (bytes == null) return '—'
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

async function backupStorage() {
  storageBackingUp.value = true
  try {
    const result = await backupRuntimeStorage()
    ElMessage.success(`数据库备份完成：${result.path}`)
    storageStatus.value = await fetchRuntimeStorageStatus()
  } finally {
    storageBackingUp.value = false
  }
}

async function checkSource(source: 'water' | 'image') {
  sourceChecking.value = source
  try {
    const result = await checkRuntimeSource(source)
    ElMessage[result.ok ? 'success' : 'warning'](result.message)
    sourceStatus.value = await fetchRuntimeSourceStatus()
  } finally {
    sourceChecking.value = null
  }
}

async function saveRuntime() {
  if (runtime.alarm_low_turbidity >= runtime.alarm_high_turbidity) {
    ElMessage.warning('报警下限必须小于上限')
    return
  }
  saving.value = true
  try {
    Object.assign(runtime, await updateRuntimeConfig(runtime))
    ElMessage.success('运行配置已保存')
  } finally {
    saving.value = false
  }
}

async function resolveAlarm(alarm: RuntimeAlarm) {
  selectedAlarm.value = alarm
  resolutionForm.operator_name = ''
  resolutionForm.adjusted = false
  resolutionForm.actual_dosage_kg_per_kt = alarm.recommended_dosage_kg_per_kt ?? 0
  resolutionForm.note = ''
  resolutionForm.actual_applied_at = formatBeijingTime(new Date().toISOString(), 'YYYY-MM-DD HH:mm:ss')
  resolutionForm.time_unknown = false
  resolutionVisible.value = true
}

async function submitResolution() {
  if (!selectedAlarm.value || !resolutionForm.operator_name.trim()) {
    ElMessage.warning('请输入处理人姓名')
    return
  }
  resolutionSubmitting.value = true
  try {
    if (resolutionForm.adjusted && !resolutionForm.time_unknown && !resolutionForm.actual_applied_at) {
      ElMessage.warning('请填写实际投药生效时间，或勾选时间不确定')
      return
    }
    const appliedAt = !resolutionForm.adjusted || resolutionForm.time_unknown ? undefined : resolutionForm.actual_applied_at.replace(' ', 'T') + '+08:00'
    await resolveRuntimeAlarm(selectedAlarm.value.id, resolutionForm.operator_name.trim(), resolutionForm.adjusted ? Number(resolutionForm.actual_dosage_kg_per_kt) : null, resolutionForm.note.trim() || undefined, appliedAt, resolutionForm.adjusted)
    resolutionVisible.value = false
    ElMessage.success(resolutionForm.adjusted ? '已记录实际调药；报警已处理，不代表水质已恢复' : '已确认报警，未记录调药操作')
    alarmPage.value = 1
    await loadRuntime()
  } finally {
    resolutionSubmitting.value = false
  }
}

function cycleProgress(row: RuntimeCycle) {
  return [row.water && '水质', row.image && '图片', row.predictions?.length && '预测', row.recommendation && '推荐', row.human_action && '人工', row.effluent && '实测']
    .filter(Boolean).join(' → ') || '等待数据'
}

function cycleSource(row: RuntimeCycle) {
  const source = String(row.water?.source || '')
  return source === 'processed_csv_replay' ? '真实历史回放' : source === 'continuous_simulation' ? '合成数据' : source || '—'
}

function cycleModel(row: RuntimeCycle) {
  const predictions = row.predictions || []
  return String(predictions[predictions.length - 1]?.model_name || '—')
}

const simulationActive = computed(() => ['running', 'paused', 'stopping'].includes(simulationStatus.value.status))

async function pollSimulation() {
  simulationStatus.value = await fetchSimulationStatus()
  const minute = simulationStatus.value.processed_minutes
  if (minute !== lastCycleRefreshMinute && (minute % 5 === 0 || ['completed', 'failed', 'stopped'].includes(simulationStatus.value.status))) {
    lastCycleRefreshMinute = minute
    await loadRuntime()
  }
}

async function startSimulation() {
  simulationStatus.value = await startContinuousSimulation({
    ...simulationForm,
    force_alarm_every_minutes: simulationForm.force_alarm_enabled ? simulationForm.force_alarm_every_minutes : null
  })
  ElMessage.success('分钟级连续模拟已启动')
}

async function simulationAction(action: 'pause' | 'resume' | 'stop') {
  simulationStatus.value = await controlSimulation(action)
  ElMessage.success(action === 'pause' ? '已暂停' : action === 'resume' ? '已继续' : '正在停止')
}

async function changeCyclePage(page: number) {
  cyclePage.value = page
  const result = await fetchRuntimeCycles(page, cyclePageSize)
  cycles.value = result.items
  cycleTotal.value = result.total
}

async function changePredictionPage(page: number) {
  predictionPage.value = page
  const result = await fetchRuntimePredictions(page, predictionPageSize)
  predictions.value = result.items
  predictionTotal.value = result.total
}

function snapshotValue(row: RuntimePrediction, key: string) {
  const value = row.input_snapshot?.[key]
  return value == null ? '—' : String(value)
}

function snapshotAny(row: RuntimePrediction, keys: string[]) {
  for (const key of keys) {
    const value = row.input_snapshot?.[key]
    if (value != null) return String(value)
  }
  return '—'
}

function formatRuntimeTime(value?: string | null) {
  const formatted = formatBeijingTime(value, 'YYYY-MM-DD HH:mm:ss')
  return formatted === '--' ? '—' : formatted
}

onMounted(async () => {
  await loadRuntime()
  await pollSimulation()
  simulationTimer = window.setInterval(pollSimulation, 1000)
})
onBeforeUnmount(() => window.clearInterval(simulationTimer))

const settingRows = [
  { key: 'floc_lag_minutes', label: '矾花图像滞后（分钟）', value: s.floc_lag_minutes, desc: '投药时刻 t 到矾花图像采集的工艺滞后' },
  { key: 'effluent_lag_minutes', label: '出水浊度滞后（分钟）', value: s.effluent_lag_minutes, desc: '投药时刻 t 到出水浊度响应的工艺滞后' },
  { key: 'default_image_sampling_minutes', label: '常规图像采样间隔（分钟）', value: s.default_image_sampling_minutes, desc: '正常工况下矾花相机采集间隔' },
  { key: 'abnormal_image_sampling_minutes', label: '异常图像采样间隔（分钟）', value: s.abnormal_image_sampling_minutes, desc: '异常工况下加密采集间隔' },
  { key: 'default_safety_margin', label: '默认安全裕度（NTU）', value: s.default_safety_margin, desc: '指标推荐时预测值与目标值之间预留的余量' },
  { key: 'pac_concentration_kg_per_l', label: 'PAC 药液浓度（kg/L）', value: s.pac_concentration_kg_per_l, desc: '泵流量与投药指标 kg/kt 换算所用浓度，一般固定' },
  { key: 'api_base_url', label: 'API 服务地址', value: s.api_base_url, desc: '后端 FastAPI 服务地址（VITE_API_BASE_URL）' }
]
</script>

<template>
  <div>
    <PageHeader title="系统设置与影子运行" description="配置报警、投药换算及外部接入占位；查看预测—报警—人工调整—结果回流记录。" />

    <el-row :gutter="14" class="status-row">
      <el-col :span="8"><div class="glass-card status-card"><span>运行模式</span><strong>影子运行</strong></div></el-col>
      <el-col :span="8"><div class="glass-card status-card"><span>活动报警</span><strong :class="activeAlarmCount ? 'danger' : 'ok'">{{ activeAlarmCount }}</strong></div></el-col>
      <el-col :span="8"><div class="glass-card status-card"><span>已记录闭环周期</span><strong>{{ cycleTotal }}</strong></div></el-col>
    </el-row>

    <el-radio-group v-model="activeTab" class="settings-nav" size="large">
      <el-radio-button label="overview">运行总览</el-radio-button>
      <el-radio-button label="realtime">实时预测</el-radio-button>
      <el-radio-button label="alarms">报警中心</el-radio-button>
      <el-radio-button label="simulation">影子运行</el-radio-button>
      <el-radio-button label="health">采集与任务</el-radio-button>
      <el-radio-button label="config">系统配置</el-radio-button>
    </el-radio-group>

    <ShadowHealthPanel v-if="activeTab === 'health'" />

    <div v-if="activeTab === 'overview'" class="overview-grid">
      <div class="glass-card section-card overview-card">
        <div class="section-heading"><h3 class="card-title">最近一次预测</h3><el-button link type="primary" @click="activeTab = 'realtime'">查看全部</el-button></div>
        <el-empty v-if="!latestPrediction" description="尚未产生预测记录" />
        <template v-else>
          <div class="overview-metric"><strong>{{ latestPrediction.predicted_turbidity == null ? '暂无有效预测' : Number(latestPrediction.predicted_turbidity).toFixed(3) }}</strong><span>NTU</span></div>
          <div class="overview-meta">预测时间：{{ formatRuntimeTime(latestPrediction.sample_time) }}</div>
          <div class="overview-meta">目标出水：{{ formatRuntimeTime(latestPrediction.target_time) }}</div>
          <div class="overview-meta">推荐 / 实际：{{ latestPrediction.recommendation ?? '—' }} / {{ latestPrediction.human_action ?? '—' }} kg/kt</div>
        </template>
      </div>
      <div class="glass-card section-card overview-card" :class="{ 'has-alarm': latestAlarm?.status === 'active' }">
        <div class="section-heading"><h3 class="card-title">当前报警</h3><el-button link type="primary" @click="activeTab = 'alarms'">报警中心</el-button></div>
        <el-empty v-if="!latestAlarm" description="暂无报警记录" />
        <template v-else>
          <el-tag :type="latestAlarm.severity === 'green' ? 'success' : 'danger'" effect="dark">{{ latestAlarm.severity === 'green' ? '绿色提醒' : '红色报警' }} · {{ latestAlarm.status === 'active' ? '未解决' : '已解决' }}</el-tag>
          <p class="overview-alarm-message">{{ latestAlarm.message }}</p>
          <div class="overview-meta">发生时间：{{ formatRuntimeTime(latestAlarm.created_at) }}</div>
          <el-button v-if="latestAlarm.status === 'active'" type="primary" size="small" @click="resolveAlarm(latestAlarm)">处理报警</el-button>
        </template>
      </div>
      <div class="glass-card section-card overview-card">
        <div class="section-heading"><h3 class="card-title">最近闭环周期</h3><el-button link type="primary" @click="activeTab = 'realtime'">查看记录</el-button></div>
        <el-empty v-if="!latestCycle" description="暂无闭环周期" />
        <template v-else>
          <div class="overview-meta">水质 / 投药：{{ formatRuntimeTime(latestCycle.sample_time) }}</div>
          <div class="overview-meta">矾花图片：{{ formatRuntimeTime(latestCycle.image_time) }}</div>
          <div class="overview-meta">目标出水：{{ formatRuntimeTime(latestCycle.target_time) }}</div>
          <div class="overview-meta">进度：{{ cycleProgress(latestCycle) }}</div>
        </template>
      </div>
    </div>

    <div v-if="activeTab === 'simulation'" class="glass-card section-card simulation-card">
      <div class="section-heading"><h3 class="card-title">分钟级连续模拟</h3><el-tag :type="simulationStatus.status === 'running' ? 'success' : simulationStatus.status === 'failed' ? 'danger' : 'info'">{{ simulationStatus.status }}</el-tag></div>
      <p class="simulation-desc">水质每分钟一条、图片每5分钟一条；图片到达后按 t+24 触发预测，出水按 t+48 每分钟回流。模拟时间可加速运行。</p>
      <el-form inline>
        <el-form-item label="数据来源"><el-select v-model="simulationForm.mode" :disabled="simulationActive" style="width: 150px"><el-option label="合成数据" value="synthetic" /><el-option label="清洗表回放" value="replay" /></el-select></el-form-item>
        <el-form-item v-if="simulationForm.mode === 'replay'" label="回放文件"><el-input v-model="simulationForm.input_path" :disabled="simulationActive" style="width: 300px" /></el-form-item>
        <el-form-item label="模拟时长"><el-input-number v-model="simulationForm.duration_minutes" :min="60" :max="10080" :disabled="simulationActive" /><span class="unit">分钟</span></el-form-item>
        <el-form-item label="每个模拟分钟"><el-input-number v-model="simulationForm.step_interval_ms" :min="10" :max="60000" :step="50" :disabled="simulationActive" /><span class="unit">毫秒</span></el-form-item>
        <el-form-item><el-checkbox v-model="simulationForm.force_alarm_enabled" :disabled="simulationActive">人为制造报警</el-checkbox></el-form-item>
        <el-form-item v-if="simulationForm.force_alarm_enabled" label="制造报警间隔"><el-input-number v-model="simulationForm.force_alarm_every_minutes" :min="5" :max="1440" :disabled="simulationActive" /><span class="unit">分钟</span></el-form-item>
        <el-form-item><el-checkbox v-model="simulationForm.auto_human_action" :disabled="simulationActive">模拟人工采纳</el-checkbox></el-form-item>
      </el-form>
      <div class="simulation-actions">
        <el-button type="success" :disabled="simulationActive" @click="startSimulation">启动连续模拟</el-button>
        <el-button v-if="simulationStatus.status === 'running'" @click="simulationAction('pause')">暂停</el-button>
        <el-button v-if="simulationStatus.status === 'paused'" type="primary" @click="simulationAction('resume')">继续</el-button>
        <el-button v-if="simulationActive" type="danger" plain @click="simulationAction('stop')">停止</el-button>
      </div>
      <el-progress :percentage="simulationStatus.progress_percent" :status="simulationStatus.status === 'completed' ? 'success' : undefined" />
      <div class="simulation-meta"><span>{{ simulationStatus.message }}</span><span>{{ simulationStatus.processed_minutes }} / {{ simulationStatus.duration_minutes }} 分钟</span><span>模拟时间：{{ formatRuntimeTime(simulationStatus.current_time) }}</span></div>
    </div>

    <div v-if="activeTab === 'realtime'" class="glass-card section-card">
      <div class="section-heading"><h3 class="card-title">预测实时数据明细</h3><el-tag type="info">共 {{ predictionTotal }} 次</el-tag></div>
      <el-empty v-if="!predictions.length" description="尚未产生预测记录" />
      <el-table v-else :data="predictions" size="default" row-key="prediction_id">
        <el-table-column type="expand"><template #default="{ row }"><div class="prediction-inputs"><span>原水浊度：{{ snapshotValue(row, 'raw_turbidity') }} NTU</span><span>原水温度：{{ snapshotValue(row, 'raw_temperature') }} ℃</span><span>原水 pH：{{ snapshotValue(row, 'raw_ph') }}</span><span>处理水量：{{ snapshotAny(row, ['flow_rate_m3h', 'flow_rate']) }} m³/h</span><span>泵流量：{{ snapshotAny(row, ['pac_pump_rate_dm3_min', 'pac_pump_rate']) }} dm³/min</span><span>实际加药指标：{{ snapshotValue(row, 'coagulant_dosage_kg_per_kt') }} kg/kt</span></div></template></el-table-column>
        <el-table-column label="预测基准时间" width="210"><template #default="{ row }">{{ formatRuntimeTime(row.sample_time) }}</template></el-table-column>
        <el-table-column label="图片时间" width="210"><template #default="{ row }">{{ formatRuntimeTime(row.image_time) }}</template></el-table-column>
        <el-table-column label="目标出水时间" width="210"><template #default="{ row }">{{ formatRuntimeTime(row.target_time) }}</template></el-table-column>
        <el-table-column label="预测值（NTU）" width="140"><template #default="{ row }"><strong>{{ row.predicted_turbidity == null ? '暂无有效预测' : Number(row.predicted_turbidity).toFixed(3) }}</strong></template></el-table-column>
        <el-table-column prop="model_name" label="预测来源" min-width="220" />
        <el-table-column label="推荐/实际（kg/kt）" width="180"><template #default="{ row }">{{ row.recommendation ?? '—' }} / {{ row.human_action ?? '—' }}</template></el-table-column>
      </el-table>
      <div v-if="predictionTotal > predictionPageSize" class="cycle-pagination"><el-pagination background layout="total, prev, pager, next" :current-page="predictionPage" :page-size="predictionPageSize" :total="predictionTotal" @current-change="changePredictionPage" /></div>
    </div>

    <div v-if="activeTab === 'config'" class="glass-card is-static section-card">
      <h3 class="card-title">工艺滞后关系</h3>
      <LagFlowDiagram />
    </div>

    <div v-if="activeTab === 'config'" class="glass-card section-card" v-loading="loading">
      <div class="section-heading"><h3 class="card-title">可编辑运行配置</h3><el-button type="primary" :loading="saving" @click="saveRuntime">保存配置</el-button></div>
      <el-form label-width="210px" class="runtime-form">
        <el-row :gutter="18">
          <el-col :span="12"><el-form-item label="PAC实际浓度（kg/L）"><el-input-number v-model="runtime.pac_concentration_kg_per_l" :min="0.001" :step="0.001" :precision="3" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="默认加药指标（kg/kt）"><el-input-number v-model="runtime.default_dosing_index_kg_per_kt" :min="0" :step="1" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="绿色报警下限（NTU）"><el-input-number v-model="runtime.alarm_low_turbidity" :min="0" :step="0.01" :precision="2" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="红色报警上限（NTU）"><el-input-number v-model="runtime.alarm_high_turbidity" :min="0.01" :step="0.01" :precision="2" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="连续异常次数"><el-input-number v-model="runtime.alarm_consecutive_count" :min="1" :max="20" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="预测间隔（分钟）"><el-input-number v-model="runtime.prediction_interval_minutes" :min="1" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="新影子队列主预警模型"><el-select v-model="runtime.shadow_primary_task"><el-option label="水质预测（其余模型作对照）" value="turbidity_prediction" /><el-option label="多模态（不可用时参考水质）" value="multimodal" /></el-select></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="传感器缺失报警（分钟）"><el-input-number v-model="runtime.missing_sensor_minutes" :min="1" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="图片缺失报警（分钟）"><el-input-number v-model="runtime.missing_image_minutes" :min="1" /></el-form-item></el-col>
        </el-row>
      </el-form>
      <el-alert title="水质接口和图片目录尚未确定，当前保持禁用；字段位置已经预留，拿到甲方信息后直接填写适配。" type="info" :closable="false" show-icon />
      <div class="source-grid">
        <div class="source-card">
          <div class="source-card-heading"><span>水质数据源</span><div class="source-card-actions"><el-tag size="small" :type="sourceStatus?.water.health === 'ready' ? 'success' : 'info'">{{ sourceStatus?.water.health === 'ready' ? '可用' : '待接入' }}</el-tag><el-switch v-model="runtime.water_source.enabled" size="small" /></div></div>
          <el-input v-model="runtime.water_source.url" size="small" placeholder="水质接口地址（待甲方提供）" class="source-input" />
          <div class="source-card-value">{{ runtime.water_source.url || '接口地址待甲方提供' }}</div>
          <div class="source-card-hint">采样频率：预计 1 分钟 / 条 · 字段映射和时滞由平台统一处理</div>
          <el-button size="small" plain :loading="sourceChecking === 'water'" @click="checkSource('water')">检查配置</el-button>
        </div>
        <div class="source-card">
          <div class="source-card-heading"><span>矾花图像源</span><div class="source-card-actions"><el-tag size="small" :type="sourceStatus?.image.health === 'ready' ? 'success' : 'info'">{{ sourceStatus?.image.health === 'ready' ? '可用' : '待接入' }}</el-tag><el-switch v-model="runtime.image_source.enabled" size="small" /></div></div>
          <el-input v-model="runtime.image_source.path" size="small" placeholder="图片文件夹路径（待甲方提供）" class="source-input" />
          <div class="source-card-value">{{ runtime.image_source.path || '图片文件夹或接口待确定' }}</div>
          <div class="source-card-hint">采集频率：预计 5 分钟 / 张 · 图片时间作为对齐基准</div>
          <el-button size="small" plain :loading="sourceChecking === 'image'" @click="checkSource('image')">检查配置</el-button>
        </div>
      </div>
      <div class="storage-card">
        <div class="source-card-heading">
          <span>运行数据存储</span>
          <div class="source-card-actions"><el-tag size="small" type="success">SQLite · {{ storageStatus?.journal_mode?.toUpperCase() || 'WAL' }}</el-tag><el-button size="small" type="primary" plain :loading="storageBackingUp" @click="backupStorage">立即备份</el-button></div>
        </div>
        <div class="storage-metrics">
          <div><strong>{{ storageStatus?.counts.cycles ?? 0 }}</strong><span>闭环周期</span></div>
          <div><strong>{{ storageStatus?.counts.predictions ?? 0 }}</strong><span>预测记录</span></div>
          <div><strong>{{ storageStatus?.counts.alarms ?? 0 }}</strong><span>报警记录</span></div>
          <div><strong>{{ storageStatus?.counts.runtime_events ?? 0 }}</strong><span>原始事件</span></div>
        </div>
        <div class="source-card-hint">数据库：{{ storageStatus?.database || 'storage/runtime/runtime.db' }} · 当前大小 {{ formatBytes(storageStatus?.size_bytes) }} · 旧 JSON 文件保留为迁移备份</div>
      </div>
    </div>

    <div v-if="activeTab === 'config'" class="glass-card is-static section-card">
      <h3 class="card-title">固定系统常量</h3>
      <el-table :data="settingRows" size="default">
        <el-table-column prop="key" label="配置项" width="300">
          <template #default="{ row }">
            <code class="setting-key">{{ row.key }}</code>
          </template>
        </el-table-column>
        <el-table-column prop="label" label="名称" width="240" />
        <el-table-column prop="value" label="当前值" width="200">
          <template #default="{ row }">
            <span class="setting-value">{{ row.value }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="desc" label="说明" />
      </el-table>
    </div>

    <div v-if="activeTab === 'alarms'" class="glass-card section-card">
      <div class="section-heading"><h3 class="card-title">全局报警历史</h3><el-button @click="loadRuntime">刷新</el-button></div>
      <div class="alarm-toolbar">
        <el-radio-group v-model="alarmFilter" size="small">
          <el-radio-button label="active">未解决（{{ activeAlarmCount }}）</el-radio-button>
          <el-radio-button label="resolved">已解决（{{ resolvedAlarmCount }}）</el-radio-button>
          <el-radio-button label="all">全部（{{ alarmCounts.all }}）</el-radio-button>
        </el-radio-group>
        <div class="alarm-search">
          <el-input v-model="alarmSearchInput" clearable placeholder="查询报警内容、处理人、备注或周期编号" @keyup.enter="searchAlarms" @clear="resetAlarmSearch" />
          <el-button type="primary" @click="searchAlarms">查询</el-button>
          <el-button v-if="alarmQuery" @click="resetAlarmSearch">重置</el-button>
        </div>
      </div>
      <div v-if="alarmQuery" class="alarm-query-hint">当前查询：{{ alarmQuery }}，找到 {{ alarmTotal }} 条</div>
      <el-empty v-if="!alarms.length" description="当前条件下没有报警记录" />
      <el-table v-else ref="alarmTableRef" :data="alarms" size="default" row-key="id">
        <el-table-column type="expand" width="44">
          <template #default="{ row }">
            <div class="alarm-detail-grid">
              <span>处理人：{{ row.resolved_by || '尚未处理' }}</span>
              <span>处理时间：{{ formatRuntimeTime(row.resolved_at) }}</span>
              <span>处理备注：{{ row.resolution_note || '—' }}</span>
              <span>实际投药生效：{{ formatRuntimeTime(row.actual_applied_at) }}</span>
              <span>对应出水时刻：{{ formatRuntimeTime(row.expected_result_at) }}</span>
              <span>数据范围：{{ row.scope || '历史记录' }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="级别" width="90"><template #default="{ row }"><el-tag :type="row.severity === 'green' ? 'success' : 'danger'">{{ row.severity === 'green' ? '绿色' : '红色' }}</el-tag></template></el-table-column>
        <el-table-column prop="message" label="报警内容" min-width="360" />
        <el-table-column label="模型推荐（kg/kt）" width="150"><template #default="{ row }">{{ row.recommended_dosage_kg_per_kt ?? '—' }}</template></el-table-column>
        <el-table-column label="实际加药（kg/kt）" width="150"><template #default="{ row }">{{ row.actual_dosage_kg_per_kt ?? '—' }}</template></el-table-column>
        <el-table-column label="发生时间" width="210"><template #default="{ row }">{{ formatRuntimeTime(row.created_at) }}</template></el-table-column>
        <el-table-column label="处理状态" width="110"><template #default="{ row }"><el-tag :type="row.status === 'active' ? 'danger' : 'info'">{{ row.status === 'active' ? '未解决' : '已解决' }}</el-tag></template></el-table-column>
        <el-table-column label="报警条件" width="120"><template #default="{ row }">{{ row.condition_status === 'ongoing' ? '仍然异常' : row.condition_status === 'recovered' ? '已恢复' : row.condition_status === 'interrupted' ? '中断 / 待确认' : '历史记录' }}</template></el-table-column>
        <el-table-column label="操作" width="150"><template #default="{ row }"><el-button v-if="row.status === 'active'" size="small" type="primary" @click="resolveAlarm(row)">处理</el-button><el-button size="small" link type="primary" @click="toggleAlarmDetail(row)">查看详情</el-button></template></el-table-column>
      </el-table>
      <div v-if="alarmTotal > alarmPageSize" class="cycle-pagination"><el-pagination background layout="total, prev, pager, next" :current-page="alarmPage" :page-size="alarmPageSize" :total="alarmTotal" @current-change="changeAlarmPage" /></div>
    </div>

    <el-dialog v-model="resolutionVisible" title="处理报警并记录人工加药" width="520px" destroy-on-close>
      <el-alert v-if="selectedAlarm" :title="selectedAlarm.message" :type="selectedAlarm.severity === 'green' ? 'success' : 'error'" :closable="false" show-icon />
      <el-form :model="resolutionForm" label-width="150px" class="resolution-form">
        <el-form-item label="处理人姓名" required><el-input v-model="resolutionForm.operator_name" placeholder="请输入姓名" /></el-form-item>
        <el-form-item label="模型推荐指标"><span>{{ selectedAlarm?.recommended_dosage_kg_per_kt ?? '暂无' }} kg/kt</span></el-form-item>
        <el-form-item label="是否实际调药"><el-switch v-model="resolutionForm.adjusted" active-text="已执行调药" inactive-text="仅确认，未调整" /></el-form-item>
        <el-form-item v-if="resolutionForm.adjusted" label="实际加药指标" required><el-input-number v-model="resolutionForm.actual_dosage_kg_per_kt" :min="0" :precision="2" :step="1" /><span class="unit">kg/kt</span></el-form-item>
        <el-form-item v-if="resolutionForm.adjusted" label="实际投药生效时间" :required="!resolutionForm.time_unknown"><el-date-picker v-model="resolutionForm.actual_applied_at" type="datetime" value-format="YYYY-MM-DD HH:mm:ss" :disabled="resolutionForm.time_unknown" placeholder="北京时间" /></el-form-item>
        <el-form-item v-if="resolutionForm.adjusted" label="时间确认"><el-checkbox v-model="resolutionForm.time_unknown">生效时间不确定，暂不关联出水结果</el-checkbox></el-form-item>
        <el-alert title="请填写该指标实际开始使用的时间（北京时间）。系统按此时间加 48 分钟关联实测；关闭报警的时间另外保存。" type="info" :closable="false" />
        <el-form-item label="处理备注"><el-input v-model="resolutionForm.note" type="textarea" :rows="3" placeholder="可填写调整原因或现场情况" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="resolutionVisible = false">取消</el-button><el-button type="primary" :loading="resolutionSubmitting" @click="submitResolution">保存并解决报警</el-button></template>
    </el-dialog>

    <div v-if="activeTab === 'realtime'" class="glass-card section-card">
      <h3 class="card-title">闭环周期记录</h3>
      <el-empty v-if="!cycles.length" description="尚未接入实时数据，暂无周期记录" />
      <el-table v-else :data="cycles" size="default">
        <el-table-column label="t 水质/投药时间" width="210"><template #default="{ row }">{{ formatRuntimeTime(row.sample_time) }}</template></el-table-column>
        <el-table-column label="t+24 图片时间" width="210"><template #default="{ row }">{{ formatRuntimeTime(row.image_time) }}</template></el-table-column>
        <el-table-column label="t+48 出水时间" width="210"><template #default="{ row }">{{ formatRuntimeTime(row.target_time) }}</template></el-table-column>
        <el-table-column label="数据来源" width="130"><template #default="{ row }">{{ cycleSource(row) }}</template></el-table-column>
        <el-table-column label="预测来源" min-width="210"><template #default="{ row }">{{ cycleModel(row) }}</template></el-table-column>
        <el-table-column label="闭环进度" min-width="300"><template #default="{ row }">{{ cycleProgress(row) }}</template></el-table-column>
        <el-table-column prop="status" label="状态" width="110" />
      </el-table>
      <div v-if="cycleTotal > cyclePageSize" class="cycle-pagination"><el-pagination background layout="total, prev, pager, next" :current-page="cyclePage" :page-size="cyclePageSize" :total="cycleTotal" @current-change="changeCyclePage" /></div>
    </div>

    <div v-if="activeTab === 'realtime'" class="glass-card section-card">
      <div class="section-heading"><h3 class="card-title">人工投药与结果回流</h3><el-button @click="loadActions()">刷新</el-button></div>
      <p>按实际投药生效时间 + 48 分钟关联对应分钟的出水实测。此处记录时间对应关系，不自动判定调药是否有效；旧记录未填写生效时间的不会推断补齐。</p>
      <el-table :data="humanActions" row-key="action_id" empty-text="暂无带独立时间记录的人工投药">
        <el-table-column prop="operator_name" label="操作人" width="100" />
        <el-table-column prop="actual_dosage_kg_per_kt" label="实际指标 kg/kt" width="150" />
        <el-table-column label="数据类别" width="110"><template #default="{ row }">{{ row.is_simulation ? '模拟记录' : '人工记录' }}</template></el-table-column>
        <el-table-column label="实际生效时间" width="190"><template #default="{ row }">{{ formatRuntimeTime(row.actual_applied_at) }}</template></el-table-column>
        <el-table-column label="对应出水时间" width="190"><template #default="{ row }">{{ formatRuntimeTime(row.expected_result_at) }}</template></el-table-column>
        <el-table-column label="出水实测 NTU" width="140"><template #default="{ row }">{{ row.observed_effluent?.value ?? '—' }}</template></el-table-column>
        <el-table-column label="关联状态" min-width="160"><template #default="{ row }">{{ actionStatus(row.association_status) }}</template></el-table-column>
      </el-table>
      <div v-if="actionTotal > actionPageSize" class="cycle-pagination"><el-pagination background layout="total, prev, pager, next" :current-page="actionPage" :page-size="actionPageSize" :total="actionTotal" @current-change="loadActions" /></div>
    </div>

    <el-alert
      :title="appStore.disclaimer"
      type="warning"
      :closable="false"
      show-icon
    />
  </div>
</template>

<style scoped>
.section-card {
  padding: 18px 22px;
  margin-bottom: 16px;
}
.status-row { margin-bottom: 16px; }
.status-card { display: flex; align-items: center; justify-content: space-between; padding: 18px 20px; }
.status-card span { color: var(--wq-text-secondary); }
.status-card strong { color: var(--wq-cyan); font-size: 22px; }
.status-card strong.danger { color: #f56c6c; }
.status-card strong.ok { color: #67c23a; }
.settings-nav { display: flex; flex-wrap: wrap; margin-bottom: 16px; }
.settings-nav :deep(.el-radio-button__inner) { min-width: 108px; }
.overview-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
.overview-card { min-height: 190px; }
.overview-card.has-alarm { border-color: rgba(245, 108, 108, 0.5); }
.overview-metric { display: flex; align-items: baseline; gap: 8px; margin: 8px 0 12px; }
.overview-metric strong { color: var(--wq-cyan); font-size: 34px; line-height: 1; }
.overview-metric span { color: var(--wq-text-secondary); font-size: 12px; }
.overview-meta { margin-top: 8px; color: var(--wq-text-secondary); font-size: 12px; }
.overview-alarm-message { min-height: 38px; margin: 12px 0 8px; line-height: 1.5; font-size: 13px; }
.alarm-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 14px; }
.alarm-toolbar-hint { color: var(--wq-text-secondary); font-size: 12px; }
.alarm-search { display: flex; align-items: center; gap: 8px; width: min(560px, 100%); }
.alarm-search :deep(.el-input) { flex: 1; }
.alarm-query-hint { margin: -4px 0 12px; color: var(--wq-text-secondary); font-size: 12px; }
.alarm-detail-grid { display: grid; grid-template-columns: 180px 240px minmax(260px, 1fr); gap: 14px; padding: 8px 20px; color: var(--wq-text-secondary); font-size: 12px; }
.source-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-top: 14px; }
.source-card { padding: 14px 16px; border: 1px dashed var(--wq-border-strong); border-radius: 10px; background: rgba(13, 30, 58, 0.35); }
.source-card-heading { display: flex; align-items: center; justify-content: space-between; color: var(--wq-text-primary); font-size: 13px; font-weight: 600; }
.source-card-actions { display: flex; align-items: center; gap: 10px; }
.source-input { margin-top: 12px; }
.source-card-value { margin-top: 12px; color: var(--wq-cyan); font-size: 13px; word-break: break-all; }
.source-card-hint { margin-top: 8px; color: var(--wq-text-secondary); font-size: 11px; line-height: 1.5; }
.storage-card { margin-top: 12px; padding: 16px; border: 1px solid var(--wq-border-strong); border-radius: 10px; background: rgba(13, 30, 58, 0.35); }
.storage-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-top: 14px; }
.storage-metrics div { display: flex; flex-direction: column; gap: 4px; padding: 10px 12px; border-radius: 8px; background: rgba(64, 158, 255, 0.08); }
.storage-metrics strong { color: var(--wq-cyan); font-size: 20px; }
.storage-metrics span { color: var(--wq-text-secondary); font-size: 11px; }
.section-heading { display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px; }
.section-heading .card-title { margin: 0; }
.runtime-form { margin-top: 10px; }
.simulation-desc { margin: 0 0 14px; color: var(--wq-text-secondary); }
.unit { margin-left: 7px; color: var(--wq-text-secondary); font-size: 12px; }
.simulation-actions { display: flex; gap: 8px; margin-bottom: 16px; }
.simulation-meta { display: flex; justify-content: space-between; margin-top: 8px; color: var(--wq-text-secondary); font-size: 12px; }
.cycle-pagination { display: flex; justify-content: flex-end; margin-top: 16px; }
.resolution-form { margin-top: 18px; }
.prediction-inputs { display: grid; grid-template-columns: repeat(3, minmax(180px, 1fr)); gap: 10px 22px; padding: 6px 18px; color: var(--wq-text-secondary); font-size: 12px; }
.prediction-inputs span { min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

@media (max-width: 900px) {
  .overview-grid { grid-template-columns: 1fr; }
  .settings-nav :deep(.el-radio-button__inner) { min-width: auto; }
  .alarm-toolbar { align-items: flex-start; flex-direction: column; }
  .alarm-search { width: 100%; }
  .alarm-detail-grid { grid-template-columns: 1fr; }
  .source-grid { grid-template-columns: 1fr; }
  .storage-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

.setting-key {
  color: var(--wq-cyan);
  font-size: 12px;
}

.setting-value {
  font-weight: 700;
  color: var(--wq-text-primary);
}
</style>
