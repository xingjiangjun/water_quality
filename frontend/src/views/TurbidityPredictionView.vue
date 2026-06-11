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

const predictionStore = usePredictionStore()

const form = reactive({
  sample_time: dayjs().format('YYYY-MM-DDTHH:mm:ss'),
  raw_turbidity: 18.5,
  raw_temperature: 16.2,
  raw_ph: 7.4,
  flow_rate: 1200,
  coagulant_dosage: 22,
  conductivity: null as number | null,
  alkalinity: null as number | null,
  coagulant_type: 'PAC',
  coagulant_concentration: null as number | null
})

const loading = ref(false)
const result = ref<TurbidityPredictionResponse | null>(null)

async function submit() {
  loading.value = true
  try {
    result.value = await predictEffluentTurbidity({ ...form })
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
  return value ? dayjs(value).format('YYYY-MM-DD HH:mm') : '--'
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
            <el-form-item label="投药量" required>
              <el-input-number v-model="form.coagulant_dosage" :min="0" :max="200" :step="0.5" style="width: 100%">
                <template #suffix>mg/L</template>
              </el-input-number>
            </el-form-item>

            <el-divider content-position="left">可选参数</el-divider>
            <el-form-item label="电导率">
              <el-input-number v-model="form.conductivity" :min="0" style="width: 100%">
                <template #suffix>μS/cm</template>
              </el-input-number>
            </el-form-item>
            <el-form-item label="碱度">
              <el-input-number v-model="form.alkalinity" :min="0" style="width: 100%">
                <template #suffix>mg/L</template>
              </el-input-number>
            </el-form-item>
            <el-form-item label="混凝剂类型">
              <el-select v-model="form.coagulant_type" style="width: 100%">
                <el-option label="PAC（聚合氯化铝）" value="PAC" />
                <el-option label="PFS（聚合硫酸铁）" value="PFS" />
                <el-option label="硫酸铝" value="ALUM" />
              </el-select>
            </el-form-item>
            <el-form-item label="配制浓度">
              <el-input-number v-model="form.coagulant_concentration" :min="0" :max="100" style="width: 100%">
                <template #suffix>%</template>
              </el-input-number>
            </el-form-item>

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
