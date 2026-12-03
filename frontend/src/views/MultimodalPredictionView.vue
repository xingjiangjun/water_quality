<script setup lang="ts">
import { reactive, ref } from 'vue'
import dayjs from 'dayjs'
import { ElMessage, type UploadFile } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import PageHeader from '@/components/common/PageHeader.vue'
import RiskTag from '@/components/common/RiskTag.vue'
import LagFlowDiagram from '@/components/common/LagFlowDiagram.vue'
import { predictMultimodal } from '@/api/multimodal'
import type { MultimodalPredictionResponse } from '@/types/multimodal'
import { formatBeijingTime } from '@/utils/time'

const form = reactive({
  sample_time: dayjs().format('YYYY-MM-DDTHH:mm:ss'),
  raw_turbidity: 6.5,
  raw_temperature: 27,
  raw_ph: 7.9,
  flow_rate: 1626,
  coagulant_dosage_kg_per_kt: 42
})

const selectedFile = ref<File | null>(null)
const previewUrl = ref('')
const loading = ref(false)
const result = ref<MultimodalPredictionResponse | null>(null)

function handleFileChange(uploadFile: UploadFile) {
  const file = uploadFile.raw
  if (!file) return
  if (!/\.(jpe?g|png|webp)$/i.test(file.name)) {
    ElMessage.warning('仅支持 jpg / jpeg / png / webp 格式的图片')
    return
  }
  selectedFile.value = file
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  previewUrl.value = URL.createObjectURL(file)
}

async function submit() {
  if (!selectedFile.value) {
    ElMessage.warning('请先选择 t + 24 min 的矾花图像')
    return
  }
  loading.value = true
  try {
    result.value = await predictMultimodal({ file: selectedFile.value, ...form })
  } catch {
    // 错误已由 http 拦截器统一提示（含"未激活多模态模型"）
  } finally {
    loading.value = false
  }
}

function formatTime(value?: string) {
  return formatBeijingTime(value)
}
</script>

<template>
  <div>
    <PageHeader
      title="多模态预测"
      description="结合 t 时刻水质投药与 t + 24 min 矾花图像，预测 t + 48 min 出水浊度。"
    >
      <template #extra>
        <el-tag type="warning" effect="dark">实验性</el-tag>
      </template>
    </PageHeader>

    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="需先在「模型训练」用多模态训练集训练并激活一个模型。多模态当前样本有限，结果仅供探索参考。"
      class="page-alert"
    />

    <div class="glass-card is-static lag-card">
      <LagFlowDiagram />
    </div>

    <el-row :gutter="16">
      <el-col :span="13">
        <div class="glass-card is-static form-card">
          <h3 class="card-title">t 时刻水质投药</h3>
          <el-form :model="form" label-width="120px" label-position="left">
            <el-form-item label="基准时刻 t" required>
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
          </el-form>

          <h3 class="card-title image-title">t + 24 min 矾花图像</h3>
          <el-upload
            drag
            :auto-upload="false"
            :show-file-list="false"
            accept=".jpg,.jpeg,.png,.webp"
            :on-change="handleFileChange"
          >
            <template v-if="previewUrl">
              <img :src="previewUrl" class="preview-image" alt="矾花图像预览" />
            </template>
            <template v-else>
              <el-icon class="upload-icon" :size="40"><UploadFilled /></el-icon>
              <div class="el-upload__text">拖拽矾花图像到此处，或<em>点击选择</em></div>
            </template>
          </el-upload>

          <el-button type="primary" size="large" :loading="loading" style="width: 100%; margin-top: 14px" @click="submit">
            多模态预测
          </el-button>
        </div>
      </el-col>

      <el-col :span="11">
        <div v-if="result" class="result-area">
          <div class="glass-card is-static result-main">
            <h3 class="card-title">预测结果</h3>
            <div class="big-value">
              <span class="metric-value">{{ result.predicted_effluent_turbidity?.toFixed(3) ?? '暂无有效预测' }}</span>
              <span class="big-unit">NTU</span>
              <RiskTag :risk="result.risk_level" />
            </div>
            <div class="meta-row">
              <span class="meta-label">不确定区间</span>
              <span v-if="result.uncertainty_range">{{ result.uncertainty_range[0].toFixed(2) }} ~ {{ result.uncertainty_range[1].toFixed(2) }} NTU</span>
              <span v-else>暂无有效区间</span>
            </div>
            <div class="meta-row">
              <span class="meta-label">目标时刻 t + 48 min</span>
              <span class="highlight">{{ formatTime(result.target_time) }}</span>
            </div>
            <div class="meta-row">
              <span class="meta-label">矾花状态</span>
              <span>{{ result.floc_state }}</span>
            </div>
            <div class="meta-row">
              <span class="meta-label">图像质量</span>
              <span>{{ (result.image_quality_score * 100).toFixed(0) }} 分</span>
            </div>
            <div class="meta-row">
              <span class="meta-label">模型</span>
              <el-tag size="small" type="info" effect="plain">{{ result.model_name }}</el-tag>
            </div>
          </div>
          <div class="feature-grid">
            <div class="glass-card feature-mini">
              <div class="feature-mini-label">矾花数量</div>
              <div class="feature-mini-value metric-value">{{ result.features.floc_count }}</div>
            </div>
            <div class="glass-card feature-mini">
              <div class="feature-mini-label">平均面积 ‰</div>
              <div class="feature-mini-value metric-value">{{ result.features.mean_area.toFixed(2) }}</div>
            </div>
            <div class="glass-card feature-mini">
              <div class="feature-mini-label">纹理熵</div>
              <div class="feature-mini-value metric-value">{{ result.features.texture_entropy.toFixed(2) }}</div>
            </div>
            <div class="glass-card feature-mini">
              <div class="feature-mini-label">清晰度</div>
              <div class="feature-mini-value metric-value">{{ (1 - result.features.blur_score).toFixed(2) }}</div>
            </div>
          </div>
          <el-alert :title="result.message" type="info" :closable="false" show-icon />
        </div>

        <el-empty v-else description="填写水质、上传矾花图像后点击「多模态预测」" class="glass-card is-static empty-card" />
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.page-alert {
  margin-bottom: 14px;
  border: 1px solid rgba(230, 162, 60, 0.35);
}

.lag-card {
  padding: 12px;
  margin-bottom: 16px;
}

.form-card {
  padding: 20px 22px;
}

.image-title {
  margin-top: 18px;
}

.preview-image {
  max-width: 100%;
  max-height: 200px;
  border-radius: 8px;
  object-fit: contain;
}

.upload-icon {
  color: var(--wq-cyan);
}

.result-area {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.result-main {
  padding: 20px 22px;
}

.big-value {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 14px;
}

.big-value .metric-value {
  font-size: 44px;
  line-height: 1;
}

.big-unit {
  color: var(--wq-text-secondary);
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

.feature-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
}

.feature-mini {
  padding: 12px;
  text-align: center;
}

.feature-mini-label {
  font-size: 11px;
  color: var(--wq-text-secondary);
}

.feature-mini-value {
  font-size: 22px;
  margin-top: 4px;
}

.empty-card {
  padding: 50px 0;
  width: 100%;
}
</style>
