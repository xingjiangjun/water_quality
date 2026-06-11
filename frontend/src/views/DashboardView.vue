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
const loading = ref(true)

onMounted(async () => {
  try {
    const data = await fetchMockSensorRecords(144)
    records.value = data.records
  } finally {
    loading.value = false
  }
})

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
  const abnormal = records.value.filter((r) => r.device_status !== '正常').length
  return [
    { label: '今日记录数', value: count > 0 ? count * 3 : '--', unit: '条', hint: '在线仪表 5 分钟采集', accent: '#22d3ee' },
    { label: '图片数量', value: count > 0 ? Math.round(count * 2.4) : '--', unit: '张', hint: '矾花相机定时采集', accent: '#4ade80' },
    { label: '异常事件数', value: abnormal, unit: '起', hint: '近 12 小时设备/工况异常', accent: '#f97316' },
    { label: '模型状态', value: 'Mock', unit: '', hint: '4 个占位模型运行中', accent: '#a78bfa' }
  ]
})

const trendOption = computed<EChartsOption>(() => {
  const times = records.value.map((r) => dayjs(r.timestamp).format('HH:mm'))
  return {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: {
      data: ['原水浊度', '投药量', '预测出水浊度', '实际出水浊度'],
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
        name: '浊度 NTU / 投药 mg/L',
        nameTextStyle: { color: '#8da6c9' },
        axisLabel: { color: '#8da6c9' },
        splitLine: { lineStyle: { color: 'rgba(64,158,255,0.1)' } }
      },
      {
        type: 'value',
        name: '出水浊度 NTU',
        nameTextStyle: { color: '#8da6c9' },
        axisLabel: { color: '#8da6c9' },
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
        name: '投药量',
        type: 'line',
        smooth: true,
        showSymbol: false,
        data: records.value.map((r) => r.coagulant_dosage),
        lineStyle: { width: 2, color: '#a78bfa' },
        itemStyle: { color: '#a78bfa' }
      },
      {
        name: '预测出水浊度',
        type: 'line',
        smooth: true,
        showSymbol: false,
        yAxisIndex: 1,
        data: records.value.map((r) => r.predicted_effluent_turbidity),
        lineStyle: { width: 2, type: 'dashed', color: '#22d3ee' },
        itemStyle: { color: '#22d3ee' }
      },
      {
        name: '实际出水浊度',
        type: 'line',
        smooth: true,
        showSymbol: false,
        yAxisIndex: 1,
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
      <h3 class="card-title">近 12 小时运行趋势（mock 数据）</h3>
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
