<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import dayjs from 'dayjs'
import type { EChartsOption } from 'echarts'
import BaseChart from '@/components/charts/BaseChart.vue'
import PageHeader from '@/components/common/PageHeader.vue'
import RiskTag from '@/components/common/RiskTag.vue'
import { predictEffluentTurbidity } from '@/api/predictions'
import { usePredictionStore } from '@/stores/prediction'
import type { TurbidityPredictionResponse } from '@/types/prediction'
import { formatBeijingTime } from '@/utils/time'

const predictionStore = usePredictionStore()

const form = reactive({
  sample_time: dayjs().format('YYYY-MM-DDTHH:mm:ss'),
  raw_turbidity: 6.5,
  raw_temperature: 27,
  raw_ph: 7.9,
  flow_rate: 1626,
  coagulant_dosage_kg_per_kt: 42
})

const loading = ref(false)
const useCurrentEffluent = ref(false)
const currentEffluent = ref<number | undefined>(undefined)
const result = ref<TurbidityPredictionResponse | null>(null)

async function submit() {
  loading.value = true
  try {
    result.value = await predictEffluentTurbidity({
      ...form,
      current_effluent_turbidity: useCurrentEffluent.value ? (currentEffluent.value ?? null) : null
    })
    predictionStore.addRecord(result.value)
  } catch {
    // 错误已由 http 拦截器统一提示
  } finally {
    loading.value = false
  }
}

const gaugeOption = computed<EChartsOption>(() => {
  const value = result.value?.predicted_effluent_turbidity ?? 0
  return {
    backgroundColor: 'transparent',
    series: [
      {
        type: 'gauge',
        min: 0,
        max: 3,
        splitNumber: 6,
        radius: '95%',
        progress: { show: true, width: 12, itemStyle: { color: '#22d3ee' } },
        axisLine: { lineStyle: { width: 12, color: [[1, 'rgba(64,158,255,0.12)']] } },
        axisTick: { show: false },
        splitLine: { distance: -20, length: 8, lineStyle: { color: '#8da6c9' } },
        axisLabel: { distance: -36, color: '#8da6c9', fontSize: 10 },
        pointer: { show: false },
        anchor: { show: false },
        title: { show: true, offsetCenter: [0, '32%'], color: '#8da6c9', fontSize: 12 },
        detail: {
          valueAnimation: true,
          offsetCenter: [0, 0],
          fontSize: 34,
          fontWeight: 700,
          color: '#67e8f9',
          formatter: (v: number) => v.toFixed(2)
        },
        data: [{ value, name: '预测出水浊度 NTU' }]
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
      title="出水浊度预测"
      description="输入 t 时刻原水水质与投药量，模型输出 t + 48 min 滞后对齐的预测出水浊度。"
    />

    <el-row :gutter="16">
      <el-col :span="11">
        <div class="glass-card is-static form-card">
          <h3 class="card-title">输入参数（t 时刻）</h3>
          <el-form :model="form" label-width="120px" label-position="left">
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
            <el-form-item label="加药指标" required>
              <el-input-number v-model="form.coagulant_dosage_kg_per_kt" :min="0" :max="200" :step="1" style="width: 100%">
                <template #suffix>kg/kt</template>
              </el-input-number>
            </el-form-item>
            <el-form-item label="出水读数辅助">
              <el-switch v-model="useCurrentEffluent" active-text="选填，不开启也可预测" />
            </el-form-item>
            <el-form-item v-if="useCurrentEffluent" label="当前出水读数">
              <el-input-number v-model="currentEffluent" :min="0" :step="0.01" :precision="4" placeholder="可留空" style="width: 100%">
                <template #suffix>NTU</template>
              </el-input-number>
            </el-form-item>
            <el-alert v-if="useCurrentEffluent" type="info" :closable="false"
              title="仅填写采样时刻实测的出水读数，不是48分钟后的出水值。留空仍使用原水与投药基础模型。"
              class="form-hint" />
            <el-alert
              type="info"
              :closable="false"
              title="加药指标 kg/kt 与模型训练特征、加药推荐输出同口径。若只有泵流量，换算式为 泵流量(dm³/min) × 60 × 浓度(kg/L) ÷ 水量(m³/h) × 1000。"
              class="form-hint"
            />

            <el-button type="primary" size="large" :loading="loading" style="width: 100%" @click="submit">
              开始预测
            </el-button>
          </el-form>
        </div>
      </el-col>

      <el-col :span="13">
        <div v-if="result" class="result-area">
          <div class="glass-card is-static result-main">
            <h3 class="card-title">预测结果</h3>
            <div class="result-grid">
              <BaseChart :option="gaugeOption" height="230px" />
              <div class="result-meta">
                <div class="meta-row">
                  <span class="meta-label">采样时刻 t</span>
                  <span class="meta-value">{{ formatTime(result.sample_time) }}</span>
                </div>
                <div class="meta-row">
                  <span class="meta-label">目标时刻 t + 48 min</span>
                  <span class="meta-value highlight">{{ formatTime(result.target_time) }}</span>
                </div>
                <div class="meta-row">
                  <span class="meta-label">不确定区间</span>
                  <span class="meta-value">
                    {{ result.uncertainty_range[0].toFixed(2) }} ~ {{ result.uncertainty_range[1].toFixed(2) }} NTU
                  </span>
                </div>
                <div class="meta-row">
                  <span class="meta-label">风险等级</span>
                  <RiskTag :risk="result.risk_level" />
                </div>
                <div class="meta-row">
                  <span class="meta-label">模型</span>
                  <el-tag size="small" type="info" effect="plain">{{ result.model_name }}</el-tag>
                </div>
              </div>
            </div>
          </div>

          <el-alert
            v-for="warning in result.warnings"
            :key="warning"
            type="error"
            :closable="false"
            show-icon
            :title="warning"
            class="warning-alert"
          />

          <div class="glass-card is-static explanation-card">
            <h3 class="card-title">预测解释</h3>
            <el-timeline>
              <el-timeline-item
                v-for="item in result.explanation_items"
                :key="item.feature"
                :hollow="true"
                type="primary"
              >
                <span class="explain-feature">{{ item.feature }}</span>
                <div class="explain-effect">{{ item.effect }}</div>
              </el-timeline-item>
            </el-timeline>
          </div>
        </div>

        <el-empty v-else description="填写左侧参数后点击「开始预测」" class="glass-card is-static empty-card" />
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.form-card {
  padding: 20px 22px;
}

.form-hint {
  margin-bottom: 16px;
}

.result-area {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.result-main {
  padding: 20px 22px;
}

.result-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  align-items: center;
  gap: 12px;
}

.meta-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 9px 0;
  border-bottom: 1px dashed var(--wq-border);
  font-size: 13px;
}

.meta-label {
  color: var(--wq-text-secondary);
}

.meta-value.highlight {
  color: var(--wq-cyan);
  font-weight: 700;
}

.warning-alert {
  border: 1px solid rgba(245, 108, 108, 0.35);
}

.explanation-card {
  padding: 20px 22px;
}

.explain-feature {
  font-family: monospace;
  font-size: 12px;
  color: var(--wq-cyan);
}

.explain-effect {
  font-size: 13px;
  margin-top: 2px;
}

.empty-card {
  padding: 60px 0;
  width: 100%;
}
</style>
