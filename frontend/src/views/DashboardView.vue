<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import dayjs from 'dayjs'
import type { EChartsOption } from 'echarts'
import { TrendCharts, MagicStick, PictureRounded } from '@element-plus/icons-vue'
import BaseChart from '@/components/charts/BaseChart.vue'
import LagFlowDiagram from '@/components/common/LagFlowDiagram.vue'
import StatCard from '@/components/common/StatCard.vue'
import { fetchMockSensorRecords } from '@/api/datasets'
import type { SensorRecord } from '@/types/dataset'

const router = useRouter()
const records = ref<SensorRecord[]>([])
const dataSource = ref('mock')
const predictionSource = ref<string | null>(null)
const loading = ref(true)

onMounted(async () => {
  try {
    const data = await fetchMockSensorRecords(144)
    records.value = data.records
    dataSource.value = data.data_source
    predictionSource.value = data.prediction_source ?? null
  } finally {
    loading.value = false
  }
})

// 预测线是否可绘：仅当有激活模型（或演示数据）回填了预测列
const hasPrediction = computed(
  () => !!predictionSource.value && records.value.some((r) => r.predicted_effluent_turbidity != null)
)
const predictionLabel = computed(() =>
  predictionSource.value ? `预测出水浊度（${predictionSource.value}）` : '预测出水浊度'
)

const featureCards = [
  {
    title: '出水浊度预测',
    desc: '输入 t 时刻水质与投药量，预测 t + 48 min 出水浊度',
    icon: TrendCharts,
    route: '/prediction/turbidity',
    accent: '#22d3ee'
  },
  {
    title: '加药量推荐',
    desc: '给定目标出水浊度，推荐安全且相对较低的混凝剂投加量',
    icon: MagicStick,
    route: '/recommendation/dosage',
    accent: '#a78bfa'
  },
  {
    title: '矾花图像评估',
    desc: '上传 t + 24 min 矾花图像，评估混凝状态并预测出水浊度',
    icon: PictureRounded,
    route: '/assessment/floc-image',
    accent: '#4ade80'
  }
]

const stats = computed(() => {
  const count = records.value.length
  // 浊度/流量为 0 的点视为仪表异常或停产时段
  const abnormal = records.value.filter((r) => r.effluent_turbidity <= 0 || r.flow_rate <= 100).length
  return [
    { label: '展示记录数', value: count || '--', unit: '条', hint: '分钟级合并数据（1 条/分钟）', accent: '#22d3ee' },
    {
      label: '数据源',
      value: dataSource.value === 'real' ? '真实' : '模拟',
      unit: '',
      hint: dataSource.value === 'real' ? '流水线处理后的水厂导出数据' : '尚未运行数据流水线',
      accent: '#4ade80'
    },
    { label: '异常数据点', value: abnormal, unit: '个', hint: '零值/低流量等可疑时段', accent: '#f97316' },
    {
      label: '预测模型',
      value: predictionSource.value ?? '未激活',
      unit: '',
      hint: predictionSource.value ? '出水浊度预测线由该模型回填' : '未激活模型，看板不绘预测线',
      accent: '#a78bfa'
    }
  ]
})

const trendOption = computed<EChartsOption>(() => {
  const times = records.value.map((r) => dayjs(r.timestamp).format('HH:mm'))
  return {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: {
      data: ['原水浊度', '投药指标', ...(hasPrediction.value ? [predictionLabel.value] : []), '实际出水浊度'],
      textStyle: { color: '#8da6c9' },
      top: 0
    },
    grid: { left: 50, right: 50, top: 36, bottom: 28 },
    xAxis: {
      type: 'category',
      data: times,
      axisLine: { lineStyle: { color: 'rgba(64,158,255,0.3)' } },
      axisLabel: { color: '#8da6c9' }
    },
    yAxis: [
      {
        type: 'value',
        name: '浊度 NTU',
        nameTextStyle: { color: '#8da6c9' },
        axisLabel: { color: '#8da6c9' },
        splitLine: { lineStyle: { color: 'rgba(64,158,255,0.1)' } }
      },
      {
        type: 'value',
        name: '投药指标 kg/kt',
        nameTextStyle: { color: '#a78bfa' },
        axisLabel: { color: '#a78bfa' },
        splitLine: { show: false }
      }
    ],
    series: [
      {
        name: '原水浊度',
        type: 'line',
        smooth: true,
        showSymbol: false,
        data: records.value.map((r) => r.raw_turbidity),
        lineStyle: { width: 2, color: '#facc15' },
        itemStyle: { color: '#facc15' },
        areaStyle: {
          color: {
            type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [
              { offset: 0, color: 'rgba(250,204,21,0.22)' },
              { offset: 1, color: 'rgba(250,204,21,0)' }
            ]
          }
        }
      },
      {
        name: '投药指标',
        type: 'line',
        smooth: true,
        showSymbol: false,
        yAxisIndex: 1,
        data: records.value.map((r) => r.coagulant_dosage_kg_per_kt),
        lineStyle: { width: 2, color: '#a78bfa' },
        itemStyle: { color: '#a78bfa' }
      },
      // 仅在有激活模型（或演示数据）回填预测列时绘制预测线，并在图例标明来源
      ...(hasPrediction.value
        ? [
            {
              name: predictionLabel.value,
              type: 'line' as const,
              smooth: true,
              showSymbol: false,
              data: records.value.map((r) => r.predicted_effluent_turbidity),
              lineStyle: { width: 2, type: 'dashed' as const, color: '#22d3ee' },
              itemStyle: { color: '#22d3ee' }
            }
          ]
        : []),
      {
        name: '实际出水浊度',
        type: 'line',
        smooth: true,
        showSymbol: false,
        data: records.value.map((r) => r.effluent_turbidity),
        lineStyle: { width: 2, color: '#4ade80' },
        itemStyle: { color: '#4ade80' }
      }
    ]
  }
})
</script>

<template>
  <div>
    <el-alert
      type="warning"
      :closable="false"
      show-icon
      title="当前系统为算法辅助决策原型，不直接控制投药设备。"
      class="dashboard-alert"
    />

    <div class="hero glass-card is-static">
      <h2 class="hero-title">水质混凝投药与矾花图像预测平台</h2>
      <p class="hero-sub">滞后对齐 · 正向预测 · 剂量寻优 · 图像评估</p>
      <LagFlowDiagram />
    </div>

    <div class="feature-grid">
      <div
        v-for="card in featureCards"
        :key="card.title"
        class="feature-card glass-card"
        :style="{ '--accent': card.accent }"
        @click="router.push(card.route)"
      >
        <div class="feature-icon">
          <el-icon :size="26"><component :is="card.icon" /></el-icon>
        </div>
        <div class="feature-title">{{ card.title }}</div>
        <div class="feature-desc">{{ card.desc }}</div>
        <div class="feature-go">进入功能 →</div>
      </div>
    </div>

    <div class="stat-grid">
      <StatCard v-for="s in stats" :key="s.label" v-bind="s" />
    </div>

    <div class="glass-card is-static trend-card" v-loading="loading">
      <h3 class="card-title">
        运行趋势（{{ dataSource === 'real' ? '真实数据 · 最近 144 分钟' : 'mock 数据' }}）
      </h3>
      <BaseChart :option="trendOption" height="360px" />
    </div>
  </div>
</template>

<style scoped>
.dashboard-alert {
  margin-bottom: 16px;
  border: 1px solid rgba(230, 162, 60, 0.35);
}

.hero {
  padding: 24px 28px 16px;
  margin-bottom: 16px;
  text-align: center;
}

.hero-title {
  margin: 0;
  font-size: 26px;
  letter-spacing: 2px;
  background: linear-gradient(90deg, #e6f1ff 10%, #67e8f9 60%, #409eff);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
}

.hero-sub {
  margin: 8px 0 14px;
  color: var(--wq-text-secondary);
  letter-spacing: 4px;
  font-size: 13px;
}

.feature-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
  margin-bottom: 16px;
}

.feature-card {
  padding: 22px;
  cursor: pointer;
}

.feature-card:hover {
  transform: translateY(-4px);
}

.feature-icon {
  display: grid;
  place-items: center;
  width: 52px;
  height: 52px;
  border-radius: 14px;
  color: var(--accent);
  background: color-mix(in srgb, var(--accent) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--accent) 40%, transparent);
  box-shadow: 0 0 16px color-mix(in srgb, var(--accent) 25%, transparent);
}

.feature-title {
  margin-top: 14px;
  font-size: 17px;
  font-weight: 700;
}

.feature-desc {
  margin-top: 8px;
  font-size: 13px;
  color: var(--wq-text-secondary);
  line-height: 1.6;
  min-height: 42px;
}

.feature-go {
  margin-top: 12px;
  font-size: 13px;
  color: var(--accent);
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 16px;
  margin-bottom: 16px;
}

.trend-card {
  padding: 20px;
}

@media (max-width: 1100px) {
  .feature-grid,
  .stat-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
