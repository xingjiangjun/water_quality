<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import dayjs from 'dayjs'
import type { EChartsOption } from 'echarts'
import BaseChart from '@/components/charts/BaseChart.vue'
import PageHeader from '@/components/common/PageHeader.vue'
import RiskTag from '@/components/common/RiskTag.vue'
import { recommendDosage } from '@/api/dosage'
import type { DosageRecommendationResponse } from '@/types/dosage'
import { formatBeijingTime } from '@/utils/time'

const form = reactive({
  sample_time: dayjs().format('YYYY-MM-DDTHH:mm:ss'),
  raw_turbidity: 6.5,
  raw_temperature: 27,
  raw_ph: 7.9,
  flow_rate: 1626,
  target_effluent_turbidity: 0.5,
  min_dosage: 5,
  max_dosage: 60,
  dosage_step: 1,
  safety_margin: 0.05,
  coagulant_concentration: 0.294
})

const loading = ref(false)
const result = ref<DosageRecommendationResponse | null>(null)

async function submit() {
  loading.value = true
  try {
    result.value = await recommendDosage({ ...form })
  } catch {
    // 错误已由 http 拦截器统一提示
  } finally {
    loading.value = false
  }
}

const curveOption = computed<EChartsOption>(() => {
  if (!result.value) return {}
  const r = result.value
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v) => `${Number(v).toFixed(3)} NTU`
    },
    grid: { left: 56, right: 24, top: 44, bottom: 40 },
    xAxis: {
      type: 'category',
      name: '投药指标 kg/kt',
      nameLocation: 'middle',
      nameGap: 26,
      nameTextStyle: { color: '#8da6c9' },
      data: r.candidate_curve.map((p) => p.dosage.toFixed(1)),
      axisLabel: { color: '#8da6c9' },
      axisLine: { lineStyle: { color: 'rgba(64,158,255,0.3)' } }
    },
    yAxis: {
      type: 'value',
      name: '预测出水浊度 NTU',
      nameTextStyle: { color: '#8da6c9' },
      axisLabel: { color: '#8da6c9' },
      splitLine: { lineStyle: { color: 'rgba(64,158,255,0.1)' } }
    },
    series: [
      {
        name: '预测出水浊度',
        type: 'line',
        smooth: true,
        showSymbol: false,
        data: r.candidate_curve.map((p) => p.predicted_effluent_turbidity),
        lineStyle: { width: 2.5, color: '#22d3ee' },
        itemStyle: { color: '#22d3ee' },
        areaStyle: {
          color: {
            type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [
              { offset: 0, color: 'rgba(34,211,238,0.25)' },
              { offset: 1, color: 'rgba(34,211,238,0)' }
            ]
          }
        },
        markLine: {
          symbol: 'none',
          label: { color: '#e6f1ff' },
          data: [
            {
              yAxis: r.target_effluent_turbidity,
              name: '目标浊度',
              lineStyle: { color: '#facc15', type: 'dashed' },
              label: { formatter: '目标 {c} NTU', position: 'insideEndTop' }
            }
          ]
        },
        markPoint: {
          symbolSize: 52,
          label: { color: '#04121f', fontWeight: 700, formatter: '推荐' },
          itemStyle: { color: '#4ade80', shadowColor: 'rgba(74,222,128,0.7)', shadowBlur: 14 },
          data: [
            {
              name: '推荐剂量',
              coord: [
                r.candidate_curve.findIndex((p) => p.dosage === r.recommended_dosage),
                r.predicted_effluent_turbidity
              ]
            }
          ]
        }
      }
    ]
  }
})

function formatTime(value?: string) {
  return formatBeijingTime(value)
}
</script>

<template>
  <div>
    <PageHeader
      title="加药量推荐"
      description="给定当前水质与目标出水浊度，正向模型扫描候选剂量，推荐安全且相对较低的投药量。"
    />

    <el-alert
      type="warning"
      :closable="false"
      show-icon
      title="推荐加药量仅用于辅助决策，需结合现场工况、运行规程和专业人员判断，不应直接用于自动控制投药设备。"
      class="page-alert"
    />

    <el-row :gutter="16">
      <el-col :span="10">
        <div class="glass-card is-static form-card">
          <h3 class="card-title">当前工况与目标</h3>
          <el-form :model="form" label-width="130px" label-position="left">
            <el-form-item label="采样时间" required>
              <el-date-picker
                v-model="form.sample_time"
                type="datetime"
                value-format="YYYY-MM-DDTHH:mm:ss"
                style="width: 100%"
              />
            </el-form-item>
            <el-form-item label="原水浊度" required>
              <el-input-number v-model="form.raw_turbidity" :min="0" :max="500" :step="0.5" style="width: 100%">
                <template #suffix>NTU</template>
              </el-input-number>
            </el-form-item>
            <el-form-item label="原水温度" required>
              <el-input-number v-model="form.raw_temperature" :min="0" :max="40" :step="0.1" style="width: 100%">
                <template #suffix>℃</template>
              </el-input-number>
            </el-form-item>
            <el-form-item label="原水 pH" required>
              <el-input-number v-model="form.raw_ph" :min="0" :max="14" :step="0.1" style="width: 100%" />
            </el-form-item>
            <el-form-item label="处理水量" required>
              <el-input-number v-model="form.flow_rate" :min="0" :step="50" style="width: 100%">
                <template #suffix>m³/h</template>
              </el-input-number>
            </el-form-item>
            <el-form-item label="目标出水浊度" required>
              <el-input-number
                v-model="form.target_effluent_turbidity"
                :min="0.05"
                :max="5"
                :step="0.05"
                style="width: 100%"
              >
                <template #suffix>NTU</template>
              </el-input-number>
            </el-form-item>

            <el-divider content-position="left">指标搜索约束（kg/kt）</el-divider>
            <el-form-item label="指标下限">
              <el-input-number v-model="form.min_dosage" :min="0" style="width: 100%">
                <template #suffix>kg/kt</template>
              </el-input-number>
            </el-form-item>
            <el-form-item label="指标上限">
              <el-input-number v-model="form.max_dosage" :min="1" style="width: 100%">
                <template #suffix>kg/kt</template>
              </el-input-number>
            </el-form-item>
            <el-form-item label="搜索步长">
              <el-input-number v-model="form.dosage_step" :min="0.1" :step="0.1" style="width: 100%">
                <template #suffix>kg/kt</template>
              </el-input-number>
            </el-form-item>
            <el-form-item label="安全裕度">
              <el-input-number v-model="form.safety_margin" :min="0" :max="1" :step="0.01" style="width: 100%">
                <template #suffix>NTU</template>
              </el-input-number>
            </el-form-item>
            <el-form-item label="PAC 药液浓度">
              <el-input-number
                v-model="form.coagulant_concentration"
                :min="0.01"
                :max="2"
                :step="0.001"
                :precision="3"
                style="width: 100%"
              >
                <template #suffix>kg/L</template>
              </el-input-number>
            </el-form-item>

            <el-button type="primary" size="large" :loading="loading" style="width: 100%" @click="submit">
              计算推荐剂量
            </el-button>
          </el-form>
        </div>
      </el-col>

      <el-col :span="14">
        <div v-if="result" class="result-area">
          <el-alert
            v-if="result.dose_sensitive === false"
            type="warning"
            :closable="false"
            show-icon
            title="当前模型对投药量不敏感，推荐仅供参考"
            description="正向模型在整个剂量区间内预测出水浊度几乎不变——多因历史数据投药量变化过小、缺乏剂量对照，模型学不出“加药→出水”的响应，推荐会退化为区间下限或上限。待积累到有投药量变化的数据后可显著改善。"
            class="insensitive-alert"
          />
          <div class="recommend-banner glass-card is-static">
            <div class="recommend-main">
              <div class="recommend-label">推荐加药指标（建议值，需人工确认）</div>
              <div class="recommend-value-row">
                <span class="metric-value recommend-value">{{ result.recommended_dosage.toFixed(1) }}</span>
                <span class="recommend-unit">kg/kt</span>
                <RiskTag :risk="result.risk_level" />
              </div>
              <div class="pump-rate-row">
                当前水量下对应加药泵流量
                <span class="pump-rate-value">{{ result.equivalent_pump_rate_lpm.toFixed(2) }}</span> dm³/min
              </div>
            </div>
            <div class="recommend-meta">
              <div class="meta-row">
                <span class="meta-label">该指标下预测出水浊度</span>
                <span>{{ result.predicted_effluent_turbidity.toFixed(3) }} NTU</span>
              </div>
              <div class="meta-row">
                <span class="meta-label">目标出水浊度</span>
                <span>{{ result.target_effluent_turbidity.toFixed(2) }} NTU</span>
              </div>
              <div class="meta-row">
                <span class="meta-label">安全裕度</span>
                <span>{{ result.safety_margin.toFixed(2) }} NTU</span>
              </div>
              <div class="meta-row">
                <span class="meta-label">目标时刻 t + 48 min</span>
                <span class="highlight">{{ formatTime(result.target_time) }}</span>
              </div>
            </div>
          </div>

          <div v-if="result.explanation_items.length" class="glass-card is-static explain-card">
            <h3 class="card-title">为什么推荐这个剂量</h3>
            <el-timeline>
              <el-timeline-item
                v-for="item in result.explanation_items"
                :key="item.feature"
                type="primary"
                :hollow="true"
              >
                <span class="explain-feature">{{ item.feature }}</span>
                <div class="explain-effect">{{ item.effect }}</div>
              </el-timeline-item>
            </el-timeline>
          </div>

          <el-alert :title="result.message" type="info" :closable="false" show-icon />

          <div class="glass-card is-static curve-card">
            <h3 class="card-title">候选剂量 - 预测出水浊度曲线</h3>
            <BaseChart :option="curveOption" height="340px" />
          </div>
        </div>

        <el-empty v-else description="填写左侧工况与目标后点击「计算推荐剂量」" class="glass-card is-static empty-card" />
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.page-alert {
  margin-bottom: 16px;
  border: 1px solid rgba(230, 162, 60, 0.35);
}

.form-card {
  padding: 20px 22px;
}

.result-area {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.recommend-banner {
  display: grid;
  grid-template-columns: 1fr 1.2fr;
  gap: 18px;
  padding: 22px 24px;
  align-items: center;
}

.recommend-label {
  font-size: 13px;
  color: var(--wq-text-secondary);
}

.recommend-value-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-top: 8px;
}

.recommend-value {
  font-size: 52px;
  line-height: 1;
}

.recommend-unit {
  color: var(--wq-text-secondary);
}

.pump-rate-row {
  margin-top: 10px;
  font-size: 13px;
  color: var(--wq-text-secondary);
}

.pump-rate-value {
  font-size: 18px;
  font-weight: 700;
  color: var(--wq-cyan);
}

.meta-row {
  display: flex;
  justify-content: space-between;
  padding: 8px 0;
  border-bottom: 1px dashed var(--wq-border);
  font-size: 13px;
}

.meta-label {
  color: var(--wq-text-secondary);
}

.highlight {
  color: var(--wq-cyan);
  font-weight: 700;
}

.explain-card {
  padding: 18px 22px;
}

.explain-feature {
  font-size: 12px;
  color: var(--wq-cyan);
}

.explain-effect {
  font-size: 13px;
  margin-top: 2px;
}

.curve-card {
  padding: 20px 22px;
}

.empty-card {
  padding: 60px 0;
  width: 100%;
}
</style>
