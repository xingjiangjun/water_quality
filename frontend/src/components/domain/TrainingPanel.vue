<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import dayjs from 'dayjs'
import type { EChartsOption } from 'echarts'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Histogram, VideoPlay } from '@element-plus/icons-vue'
import BaseChart from '@/components/charts/BaseChart.vue'
import {
  activateExperiment,
  deactivateModel,
  deleteExperiment,
  fetchAlgorithms,
  fetchExperiment,
  fetchExperiments,
  fetchTrainingDatasets,
  runExperiment
} from '@/api/training'
import type { AlgorithmInfo, DatasetInfo, Experiment, FeatureCatalogItem } from '@/types/training'

const algorithms = ref<AlgorithmInfo[]>([])
const datasets = ref<DatasetInfo[]>([])
const experiments = ref<Experiment[]>([])
const activeId = ref<string | null>(null)

const loading = ref(true)
const training = ref(false)
const detail = ref<Experiment | null>(null)
const detailVisible = ref(false)

const form = reactive({
  name: '',
  dataset_name: '',
  algorithm: 'lightgbm',
  features: [] as string[],
  train_ratio: 0.8,
  params: {} as Record<string, number>
})

const currentAlgo = computed(() => algorithms.value.find((a) => a.name === form.algorithm))
const currentDataset = computed(() => datasets.value.find((d) => d.name === form.dataset_name))
// 当前数据集的完整特征目录（可勾选；required 特征锁定必选）
const featureCatalog = computed(() => currentDataset.value?.feature_catalog ?? [])
const defaultFeatureNames = computed(() =>
  featureCatalog.value.filter((f) => f.default || f.required).map((f) => f.name)
)

function restoreDefaultFeatures() {
  form.features = [...defaultFeatureNames.value]
}

// 特征分组：历史特征动辄几十个，折叠起来避免淹没关键特征。
// 顺序即展示顺序；collapsed 为该组的默认折叠状态。
const GROUP_META: { key: string; title: string; collapsed: boolean }[] = [
  { key: 'lever', title: '决策变量（剂量搜索对象）', collapsed: false },
  { key: 'recommended', title: '建议输入', collapsed: false },
  { key: 'history', title: '历史特征（t 时刻及之前的统计量）', collapsed: true },
  { key: 'discouraged', title: '不建议输入 ⚠', collapsed: true }
]

interface FeatureGroup {
  key: string
  title: string
  collapsed: boolean
  items: FeatureCatalogItem[]
}

const featureGroups = computed<FeatureGroup[]>(() =>
  GROUP_META.map((g) => ({ ...g, items: featureCatalog.value.filter((f) => f.group === g.key) })).filter(
    (g) => g.items.length > 0
  )
)

// 只记录被用户手动切换过的组，其余沿用各组的默认折叠状态
const groupOverrides = ref<Record<string, boolean>>({})

function isGroupOpen(g: FeatureGroup): boolean {
  return groupOverrides.value[g.key] ?? !g.collapsed
}

function toggleGroup(key: string) {
  const g = featureGroups.value.find((x) => x.key === key)
  if (g) groupOverrides.value = { ...groupOverrides.value, [key]: !isGroupOpen(g) }
}

function selectedInGroup(g: FeatureGroup): number {
  return g.items.filter((f) => form.features.includes(f.name)).length
}

function selectGroup(g: FeatureGroup, on: boolean) {
  const names = g.items.filter((f) => !f.required).map((f) => f.name)
  form.features = on
    ? [...new Set([...form.features, ...names])]
    : form.features.filter((n) => !names.includes(n))
}

onMounted(async () => {
  try {
    const [algos, ds, exps] = await Promise.all([
      fetchAlgorithms(),
      fetchTrainingDatasets(),
      fetchExperiments()
    ])
    algorithms.value = algos
    datasets.value = ds.datasets
    if (ds.datasets.length > 0) {
      form.dataset_name = ds.datasets[0].name
    }
    experiments.value = exps.experiments
    activeId.value = exps.active_experiment_id
    syncParams()
  } finally {
    loading.value = false
  }
})

// 切换数据集时，勾选重置为该数据集的默认特征（required 始终包含）
watch(
  () => form.dataset_name,
  () => {
    restoreDefaultFeatures()
  },
  { immediate: false }
)

// 切换算法时重置超参为该算法默认值
watch(() => form.algorithm, syncParams)
function syncParams() {
  const specs = currentAlgo.value?.param_specs ?? []
  form.params = Object.fromEntries(specs.map((s) => [s.name, s.default]))
}

const hasDataset = computed(() => datasets.value.length > 0)

async function refreshExperiments() {
  const exps = await fetchExperiments()
  experiments.value = exps.experiments
  activeId.value = exps.active_experiment_id
}

async function train() {
  // required 特征（如折算投药指标）为剂量搜索的决策变量，强制并入
  const required = featureCatalog.value.filter((f) => f.required).map((f) => f.name)
  const features = [...new Set([...form.features, ...required])]
  if (features.length === 0) {
    ElMessage.warning('请至少勾选一个输入特征')
    return
  }
  training.value = true
  try {
    const exp = await runExperiment({
      name: form.name,
      dataset_name: form.dataset_name,
      algorithm: form.algorithm,
      features,
      params: form.params,
      train_ratio: form.train_ratio
    })
    ElMessage.success(`训练完成：测试 MAE ${exp.test_metrics.mae}`)
    form.name = ''
    await refreshExperiments()
  } catch {
    // 错误已由 http 拦截器统一提示
  } finally {
    training.value = false
  }
}

async function showDetail(exp: Experiment) {
  detail.value = await fetchExperiment(exp.experiment_id)
  detailVisible.value = true
}

/** 任务名 → 它驱动的页面。出水浊度预测与加药推荐是两个独立模型，各自激活。 */
const TASK_LABELS: Record<string, string> = {
  turbidity_prediction: '出水浊度预测',
  dosage_forward: '加药量推荐',
  floc_assessment: '矾花图像评估',
  multimodal: '多模态预测'
}

async function activate(exp: Experiment) {
  try {
    const { task } = await activateExperiment(exp.experiment_id)
    ElMessage.success(`已将「${exp.name}」设为${TASK_LABELS[task] ?? task}的当前模型`)
    await refreshExperiments()
  } catch {
    // 错误已由 http 拦截器统一提示（含特征不可用提示）
  }
}

/** 取消某实验的激活。取消后该页面不再有可用模型（无 mock 兜底），会提示先训练并激活。 */
async function deactivate(exp: Experiment) {
  await deactivateModel(exp.target_task)
  ElMessage.success(`已取消「${exp.name}」的激活，${TASK_LABELS[exp.target_task] ?? exp.target_task}暂无可用模型`)
  await refreshExperiments()
}

async function remove(exp: Experiment) {
  try {
    await ElMessageBox.confirm(`确定删除实验「${exp.name}」？`, '删除确认', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  await deleteExperiment(exp.experiment_id)
  ElMessage.success('已删除')
  await refreshExperiments()
}

function datasetTag(name: string): { label: string; type: 'primary' | 'success' | 'warning' } {
  if (name === 'train_image_forward') return { label: '图像', type: 'success' }
  if (name === 'train_multimodal') return { label: '多模态', type: 'warning' }
  return { label: '表格', type: 'primary' }
}

/** cv_metrics 是有效指标（不是 skipped 占位符）时返回 true */
function hasCvMetrics(cv: unknown): cv is import('@/types/training').Metrics {
  return cv !== null && cv !== undefined && typeof cv === 'object' && !('skipped' in (cv as object))
}

function featureLabel(name: string) {
  for (const d of datasets.value) {
    const f = d.feature_catalog.find((x) => x.name === name)
    if (f) return f.label
  }
  return name
}

// 实验列表按测试 MAE 升序（越小越好）便于对比
const sortedExperiments = computed(() =>
  [...experiments.value].sort((a, b) => a.test_metrics.mae - b.test_metrics.mae)
)

const scatterOption = computed<EChartsOption>(() => {
  const points = detail.value?.scatter ?? []
  const vals = points.flatMap((p) => [p.actual, p.predicted])
  const maxVal = vals.length ? Math.max(...vals) * 1.05 : 1
  return {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'item', formatter: (p: any) => `实际 ${p.value[0]}<br/>预测 ${p.value[1]}` },
    grid: { left: 52, right: 24, top: 24, bottom: 44 },
    xAxis: {
      type: 'value', name: '实际出水浊度 NTU', min: 0, max: maxVal,
      nameLocation: 'middle', nameGap: 28, nameTextStyle: { color: '#8da6c9' },
      axisLabel: { color: '#8da6c9' }, splitLine: { lineStyle: { color: 'rgba(64,158,255,0.1)' } }
    },
    yAxis: {
      type: 'value', name: '预测 NTU', min: 0, max: maxVal,
      nameTextStyle: { color: '#8da6c9' }, axisLabel: { color: '#8da6c9' },
      splitLine: { lineStyle: { color: 'rgba(64,158,255,0.1)' } }
    },
    series: [
      {
        type: 'scatter', symbolSize: 5,
        data: points.map((p) => [p.actual, p.predicted]),
        itemStyle: { color: 'rgba(34,211,238,0.5)' }
      },
      {
        // 理想对角线 y=x
        type: 'line', data: [[0, 0], [maxVal, maxVal]], symbol: 'none',
        lineStyle: { color: '#facc15', type: 'dashed', width: 1 }, tooltip: { show: false }
      }
    ]
  }
})

const importanceOption = computed<EChartsOption>(() => {
  const imp = detail.value?.feature_importance
  if (!imp) return {}
  const entries = Object.entries(imp).sort((a, b) => a[1] - b[1])
  return {
    backgroundColor: 'transparent',
    grid: { left: 110, right: 24, top: 10, bottom: 24 },
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'value', axisLabel: { color: '#8da6c9' }, splitLine: { lineStyle: { color: 'rgba(64,158,255,0.1)' } } },
    yAxis: {
      type: 'category', data: entries.map(([f]) => featureLabel(f)),
      axisLabel: { color: '#8da6c9' }
    },
    series: [
      {
        type: 'bar', data: entries.map(([, v]) => v),
        itemStyle: { color: '#22d3ee', borderRadius: [0, 4, 4, 0] }, barWidth: '60%'
      }
    ]
  }
})
</script>

<template>
  <div v-loading="loading">
    <el-alert
      v-if="!loading && !hasDataset"
      type="warning"
      :closable="false"
      show-icon
      title="尚无训练数据集：请先在「数据中心 → 数据处理」运行清洗流水线生成 train_tabular_forward。"
      class="no-data-alert"
    />

    <el-row :gutter="16">
      <!-- 左：训练配置 -->
      <el-col :span="9">
        <div class="glass-card is-static section-card">
          <h3 class="card-title">训练配置</h3>
          <el-form label-position="top" :disabled="!hasDataset">
            <el-form-item label="训练数据集">
              <el-select v-model="form.dataset_name" style="width: 100%">
                <el-option v-for="d in datasets" :key="d.name" :label="d.title" :value="d.name" />
              </el-select>
              <div v-if="currentDataset" class="algo-desc">
                {{ currentDataset.rows }} 行 ·
                {{ dayjs(currentDataset.start).format('YYYY-MM-DD') }} ~ {{ dayjs(currentDataset.end).format('YYYY-MM-DD') }}
              </div>
            </el-form-item>

            <el-form-item label="实验名称（留空自动命名）">
              <el-input v-model="form.name" placeholder="如 LightGBM-矾花-v1" />
            </el-form-item>

            <el-form-item label="算法框架">
              <el-select v-model="form.algorithm" style="width: 100%">
                <el-option
                  v-for="algo in algorithms"
                  :key="algo.name"
                  :label="algo.label + (algo.is_baseline ? '（基线）' : '')"
                  :value="algo.name"
                />
              </el-select>
              <div v-if="currentAlgo" class="algo-desc">{{ currentAlgo.description }}</div>
            </el-form-item>

            <el-form-item>
              <template #label>
                <span>输入特征（已选 {{ form.features.length }} 个）</span>
                <el-button link type="primary" size="small" style="margin-left: 8px" @click="restoreDefaultFeatures">
                  恢复默认
                </el-button>
              </template>
              <el-checkbox-group v-model="form.features" class="feature-groups">
                <!-- 按用途分组：历史特征往往有几十个，默认折叠，避免淹没关键特征 -->
                <div v-for="g in featureGroups" :key="g.key" class="feature-group">
                  <div class="feature-group-head">
                    <el-button link size="small" @click="toggleGroup(g.key)">
                      <span class="group-caret">{{ isGroupOpen(g) ? '▾' : '▸' }}</span>
                      {{ g.title }}
                      <span class="group-count">{{ selectedInGroup(g) }}/{{ g.items.length }}</span>
                    </el-button>
                    <span class="group-actions">
                      <el-button link type="primary" size="small" @click="selectGroup(g, true)">全选</el-button>
                      <el-button link size="small" @click="selectGroup(g, false)">清空</el-button>
                    </span>
                  </div>
                  <div v-show="isGroupOpen(g)" class="feature-list">
                    <el-tooltip
                      v-for="f in g.items"
                      :key="f.name"
                      :content="f.required ? `${f.reason}（必选，自动包含）` : f.reason"
                      placement="top"
                    >
                      <el-checkbox
                        :value="f.name"
                        :disabled="f.required"
                        :class="{ 'feature-discouraged': f.group === 'discouraged' }"
                      >
                        {{ f.label }}<span v-if="f.unit" class="feature-unit">({{ f.unit }})</span>
                        <span v-if="f.group === 'discouraged'" class="feature-warn">⚠</span>
                      </el-checkbox>
                    </el-tooltip>
                  </div>
                </div>
              </el-checkbox-group>
              <div class="feature-fixed-hint">
                带 ⚠ 的特征不建议用于正向模型（悬停查看原因）；折算投药指标为剂量搜索决策变量，必选。
              </div>
            </el-form-item>

            <el-form-item :label="`训练集比例：${(form.train_ratio * 100).toFixed(0)}% / 测试 ${((1 - form.train_ratio) * 100).toFixed(0)}%`">
              <el-slider v-model="form.train_ratio" :min="0.6" :max="0.9" :step="0.05" />
              <div class="hint-text">按时间顺序切分：前段训练、后段测试，不打乱。</div>
            </el-form-item>

            <template v-if="currentAlgo?.param_specs.length">
              <el-divider content-position="left">超参数</el-divider>
              <el-form-item v-for="spec in currentAlgo.param_specs" :key="spec.name" :label="spec.label">
                <el-input-number
                  v-model="form.params[spec.name]"
                  :min="spec.min ?? undefined"
                  :max="spec.max ?? undefined"
                  :step="spec.type === 'float' ? 0.01 : 1"
                  :precision="spec.type === 'float' ? 3 : 0"
                  style="width: 100%"
                />
              </el-form-item>
            </template>

            <el-button
              type="primary"
              size="large"
              :icon="VideoPlay"
              :loading="training"
              :disabled="!hasDataset"
              style="width: 100%"
              @click="train"
            >
              {{ training ? '训练中…' : '开始训练' }}
            </el-button>
          </el-form>
        </div>
      </el-col>

      <!-- 右：实验列表 -->
      <el-col :span="15">
        <div class="glass-card is-static section-card">
          <div class="list-head">
            <h3 class="card-title list-title">实验对比（按测试 MAE 升序）</h3>

          </div>
          <el-alert
            type="info"
            :closable="false"
            show-icon
            title="数据不全时各框架的高低仅供参考；待全量数据到位后，固定特征与切分重跑即可公平对比。激活后：表格模型→出水浊度预测/加药推荐，图像模型→矾花评估，多模态模型→多模态预测。"
            class="compare-hint"
          />
          <el-table :data="sortedExperiments" size="small" :empty-text="hasDataset ? '尚无实验，左侧配置后点击开始训练' : '请先生成训练数据'">
            <el-table-column label="实验" min-width="150">
              <template #default="{ row }">
                <div class="exp-name">
                  {{ row.name }}
                  <el-tag v-if="row.is_active" type="warning" size="small" effect="dark">当前使用</el-tag>
                  <el-tag v-if="row.is_baseline" type="info" size="small" effect="plain">基线</el-tag>
                </div>
                <div class="exp-sub">
                  <el-tag size="small" effect="plain" :type="datasetTag(row.dataset_name).type">
                    {{ datasetTag(row.dataset_name).label }}
                  </el-tag>
                  {{ row.algorithm_label }} · {{ dayjs(row.created_at).format('MM-DD HH:mm') }}
                </div>
              </template>
            </el-table-column>
            <el-table-column label="同分布（交叉验证）" align="center">
              <el-table-column label="R²" width="76" align="center">
                <template #default="{ row }">{{ hasCvMetrics(row.cv_metrics) ? row.cv_metrics.r2 : '—' }}</template>
              </el-table-column>
              <el-table-column label="达标率" width="80" align="center">
                <template #default="{ row }">
                  <span class="metric-cell">{{ hasCvMetrics(row.cv_metrics) ? row.cv_metrics.within_tolerance_pct + '%' : '—' }}</span>
                </template>
              </el-table-column>
            </el-table-column>
            <el-table-column label="部署（时间外推）" align="center">
              <el-table-column label="MAE" width="80" align="center" sortable :sort-by="(r:Experiment)=>r.test_metrics.mae">
                <template #default="{ row }">{{ row.test_metrics.mae }}</template>
              </el-table-column>
              <el-table-column label="R²" width="76" align="center">
                <template #default="{ row }">{{ row.test_metrics.r2 }}</template>
              </el-table-column>
              <el-table-column label="达标率" width="80" align="center">
                <template #default="{ row }">{{ row.test_metrics.within_tolerance_pct }}%</template>
              </el-table-column>
            </el-table-column>
            <el-table-column label="操作" width="170" fixed="right">
              <template #default="{ row }">
                <el-button size="small" :icon="Histogram" @click="showDetail(row)">详情</el-button>
                <el-button
                  v-if="!row.is_active"
                  size="small"
                  type="primary"
                  :disabled="row.is_baseline"
                  @click="activate(row)"
                >
                  激活
                </el-button>
                <el-button v-else size="small" @click="deactivate(row)">取消激活</el-button>
                <el-button size="small" type="danger" link :icon="Delete" @click="remove(row)" />
              </template>
            </el-table-column>
          </el-table>
        </div>
      </el-col>
    </el-row>

    <!-- 详情抽屉 -->
    <el-drawer v-model="detailVisible" :title="detail?.name" size="56%" direction="rtl">
      <template v-if="detail">
        <el-descriptions :column="2" border size="small" class="detail-desc">
          <el-descriptions-item label="算法">{{ detail.algorithm_label }}</el-descriptions-item>
          <el-descriptions-item label="样本">
            {{ detail.data.used_rows }} 行（剔除 {{ detail.data.dropped_rows }}）
          </el-descriptions-item>
          <el-descriptions-item label="训练 / 测试">
            {{ detail.data.train_rows }} / {{ detail.data.test_rows }}
          </el-descriptions-item>
          <el-descriptions-item label="切分时刻">{{ detail.data.split_time }}</el-descriptions-item>
          <el-descriptions-item label="特征" :span="2">
            {{ detail.features.map(featureLabel).join('、') }}
          </el-descriptions-item>
        </el-descriptions>

        <div v-if="hasCvMetrics(detail.cv_metrics)" class="metric-caption">
          同分布口径 · 按天分组 {{ (detail.cv_metrics as any).folds }} 折交叉验证（衡量特征学习力，无相邻分钟偷看）
        </div>
        <div v-if="hasCvMetrics(detail.cv_metrics)" class="metric-row">
          <div class="metric-box">
            <div class="metric-label">MAE</div>
            <div class="metric-num metric-value">{{ (detail.cv_metrics as any).mae }}</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">RMSE</div>
            <div class="metric-num metric-value">{{ (detail.cv_metrics as any).rmse }}</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">R²</div>
            <div class="metric-num metric-value">{{ (detail.cv_metrics as any).r2 }}</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">达标率(±{{ (detail.cv_metrics as any).tolerance_ntu }})</div>
            <div class="metric-num metric-value">{{ (detail.cv_metrics as any).within_tolerance_pct }}%</div>
          </div>
        </div>
        <div v-else-if="detail.cv_metrics && 'skipped' in detail.cv_metrics" class="metric-caption metric-skipped">
          同分布交叉验证未运行：{{ (detail.cv_metrics as any).reason }}
        </div>

        <div class="metric-caption">
          部署口径 · 按时间前段训练/后段测试（反映真实外推能力，数据不足一年时偏保守）
        </div>
        <div class="metric-row">
          <div class="metric-box">
            <div class="metric-label">MAE</div>
            <div class="metric-num metric-value">{{ detail.test_metrics.mae }}</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">RMSE</div>
            <div class="metric-num metric-value">{{ detail.test_metrics.rmse }}</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">R²</div>
            <div class="metric-num metric-value">{{ detail.test_metrics.r2 }}</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">达标率(±{{ detail.test_metrics.tolerance_ntu }})</div>
            <div class="metric-num metric-value">{{ detail.test_metrics.within_tolerance_pct }}%</div>
          </div>
        </div>
        <div v-if="detail.deployed_on_full_data" class="metric-caption">
          注：上线模型已用全部数据重训，上方两套指标均由未见其测试数据的模型评估。
        </div>

        <el-alert
          v-if="detail.blocking_features && detail.blocking_features.length"
          type="warning"
          :closable="false"
          show-icon
          :title="`该实验用了预测时无法获得的特征（${detail.blocking_features.map(featureLabel).join('、')}），可离线对比但不能激活上线。`"
          class="block-alert"
        />

        <h4 class="detail-section-title">预测 vs 实际（测试集，越靠近黄线越准）</h4>
        <BaseChart :option="scatterOption" height="300px" />

        <template v-if="detail.feature_importance">
          <h4 class="detail-section-title">特征重要度</h4>
          <BaseChart :option="importanceOption" height="220px" />
        </template>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
.no-data-alert,
.compare-hint {
  margin-bottom: 14px;
}

.section-card {
  padding: 18px 20px;
}

.algo-desc {
  font-size: 12px;
  color: var(--wq-text-secondary);
  margin-top: 6px;
  line-height: 1.6;
}


.feature-groups {
  display: block;
  width: 100%;
}

.feature-group + .feature-group {
  margin-top: 6px;
  border-top: 1px dashed var(--wq-border);
  padding-top: 6px;
}

.feature-group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  line-height: 22px;
}

.group-caret {
  display: inline-block;
  width: 12px;
  color: var(--wq-text-secondary);
}

.group-count {
  margin-left: 6px;
  font-size: 11px;
  color: var(--wq-text-secondary);
}

.group-actions {
  display: flex;
  gap: 4px;
}

.feature-list {
  display: flex;
  flex-wrap: wrap;
  column-gap: 16px;
  row-gap: 2px;
}

.feature-list :deep(.el-checkbox) {
  margin-right: 0;
  height: 26px;
}

.feature-discouraged :deep(.el-checkbox__label) {
  color: var(--wq-text-secondary);
}

.feature-warn {
  color: #e6a23c;
  margin-left: 2px;
  font-size: 11px;
}

.feature-fixed-hint {
  font-size: 11px;
  color: var(--wq-text-secondary);
  margin-top: 8px;
}

.feature-unit {
  color: var(--wq-text-secondary);
  font-size: 11px;
  margin-left: 2px;
}

.hint-text {
  font-size: 11px;
  color: var(--wq-text-secondary);
  margin-top: 4px;
}

.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.list-title {
  margin-bottom: 12px;
}

.exp-name {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}

.exp-sub {
  font-size: 11px;
  color: var(--wq-text-secondary);
}

.metric-cell {
  color: var(--wq-cyan);
  font-weight: 700;
}

.detail-desc {
  margin-bottom: 16px;
}

.metric-row {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  margin-bottom: 16px;
}

.metric-caption {
  font-size: 12px;
  color: var(--wq-text-secondary);
  margin: 4px 0 8px;
}

.metric-box {
  text-align: center;
  padding: 12px;
  border-radius: 10px;
  background: rgba(13, 30, 58, 0.5);
  border: 1px solid var(--wq-border);
}

.metric-label {
  font-size: 11px;
  color: var(--wq-text-secondary);
}

.metric-num {
  font-size: 24px;
  margin-top: 4px;
}

.detail-section-title {
  font-size: 14px;
  margin: 18px 0 10px;
}

.block-alert {
  margin-bottom: 8px;
}
</style>
