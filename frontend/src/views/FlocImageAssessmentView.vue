<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import dayjs from 'dayjs'
import { ElMessage, type UploadFile } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import PageHeader from '@/components/common/PageHeader.vue'
import RiskTag from '@/components/common/RiskTag.vue'
import { assessFlocImage } from '@/api/images'
import type { FlocImageAssessmentResponse } from '@/types/image'

const form = reactive({
  image_time: dayjs().format('YYYY-MM-DDTHH:mm:ss'),
  camera_id: 'CAM-01',
  camera_position: '絮凝池末端',
  raw_turbidity: null as number | null,
  raw_temperature: null as number | null,
  raw_ph: null as number | null,
  flow_rate: null as number | null,
  coagulant_dosage: null as number | null
})

const selectedFile = ref<File | null>(null)
const previewUrl = ref('')
const loading = ref(false)
const result = ref<FlocImageAssessmentResponse | null>(null)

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
    ElMessage.warning('请先选择矾花图像文件')
    return
  }
  loading.value = true
  try {
    result.value = await assessFlocImage({ file: selectedFile.value, ...form })
  } catch {
    // 错误已由 http 拦截器统一提示
  } finally {
    loading.value = false
  }
}

const stateTagType = computed(() => {
  switch (result.value?.floc_state) {
    case '适中':
      return 'success'
    case '图像质量不足':
      return 'info'
    case '疑似过量':
      return 'danger'
    default:
      return 'warning'
  }
})

const featureCards = computed(() => {
  const f = result.value?.features
  if (!f) return []
  return [
    { label: '矾花数量', value: String(f.floc_count), unit: '个' },
    { label: '平均面积', value: f.mean_area.toFixed(1), unit: 'px²' },
    { label: '纹理复杂度', value: f.texture_entropy.toFixed(2), unit: '' },
    { label: '图像清晰度', value: (1 - f.blur_score).toFixed(2), unit: '' }
  ]
})

function formatTime(value?: string) {
  return value ? dayjs(value).format('YYYY-MM-DD HH:mm') : '--'
}
</script>

<template>
  <div>
    <PageHeader
      title="矾花图像评估"
      description="上传 t + 24 min 采集的矾花图像，评估混凝状态并预测 t + 48 min（即图像时刻 + 24 min）出水浊度。"
    />

    <el-row :gutter="16">
      <el-col :span="11">
        <div class="glass-card is-static form-card">
          <h3 class="card-title">图像与采集信息</h3>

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
              <el-icon class="upload-icon" :size="44"><UploadFilled /></el-icon>
              <div class="el-upload__text">拖拽图片到此处，或<em>点击选择</em></div>
              <div class="upload-tip">支持 jpg / jpeg / png / webp，不超过 10 MB</div>
            </template>
          </el-upload>

          <el-form :model="form" label-width="110px" label-position="left" class="upload-form">
            <el-form-item label="图像时间" required>
              <el-date-picker
                v-model="form.image_time"
                type="datetime"
                value-format="YYYY-MM-DDTHH:mm:ss"
                style="width: 100%"
              />
            </el-form-item>
            <el-form-item label="相机编号">
              <el-input v-model="form.camera_id" />
            </el-form-item>
            <el-form-item label="安装位置">
              <el-input v-model="form.camera_position" />
            </el-form-item>

            <el-collapse class="context-collapse">
              <el-collapse-item title="可选：同期水质上下文" name="context">
                <el-form-item label="原水浊度">
                  <el-input-number v-model="form.raw_turbidity" :min="0" style="width: 100%">
                    <template #suffix>NTU</template>
                  </el-input-number>
                </el-form-item>
                <el-form-item label="原水温度">
                  <el-input-number v-model="form.raw_temperature" :min="0" :max="40" style="width: 100%">
                    <template #suffix>℃</template>
                  </el-input-number>
                </el-form-item>
                <el-form-item label="原水 pH">
                  <el-input-number v-model="form.raw_ph" :min="0" :max="14" :step="0.1" style="width: 100%" />
                </el-form-item>
                <el-form-item label="处理水量">
                  <el-input-number v-model="form.flow_rate" :min="0" style="width: 100%">
                    <template #suffix>m³/h</template>
                  </el-input-number>
                </el-form-item>
                <el-form-item label="投药量">
                  <el-input-number v-model="form.coagulant_dosage" :min="0" style="width: 100%">
                    <template #suffix>mg/L</template>
                  </el-input-number>
                </el-form-item>
              </el-collapse-item>
            </el-collapse>

            <el-button
              type="primary"
              size="large"
              :loading="loading"
              style="width: 100%; margin-top: 14px"
              @click="submit"
            >
              开始评估
            </el-button>
          </el-form>
        </div>
      </el-col>

      <el-col :span="13">
        <div v-if="result" class="result-area">
          <div class="glass-card is-static result-card">
            <h3 class="card-title">评估结果</h3>
            <div class="state-row">
              <div class="state-block">
                <div class="state-label">矾花状态</div>
                <el-tag :type="stateTagType" effect="dark" size="large" class="state-tag">
                  {{ result.floc_state }}
                </el-tag>
              </div>
              <div class="state-block">
                <div class="state-label">预测出水浊度</div>
                <div class="state-value metric-value">
                  {{ result.predicted_effluent_turbidity.toFixed(2) }}
                  <span class="state-unit">NTU</span>
                </div>
              </div>
              <div class="state-block">
                <div class="state-label">风险等级</div>
                <RiskTag :risk="result.risk_level" />
              </div>
            </div>

            <el-progress
              :percentage="Math.round(result.image_quality_score * 100)"
              :stroke-width="10"
              striped
              class="quality-progress"
            >
              <span class="quality-text">图像质量 {{ (result.image_quality_score * 100).toFixed(0) }} 分</span>
            </el-progress>

            <el-descriptions :column="2" border size="small" class="result-desc">
              <el-descriptions-item label="图像编号">{{ result.image_id }}</el-descriptions-item>
              <el-descriptions-item label="模型">{{ result.model_name }}</el-descriptions-item>
              <el-descriptions-item label="图像时刻">{{ formatTime(result.image_time) }}</el-descriptions-item>
              <el-descriptions-item label="对应出水时刻（+24 min）">
                <span class="highlight">{{ formatTime(result.target_time) }}</span>
              </el-descriptions-item>
            </el-descriptions>
          </div>

          <div class="feature-grid">
            <div v-for="card in featureCards" :key="card.label" class="glass-card feature-mini">
              <div class="feature-mini-label">{{ card.label }}</div>
              <div class="feature-mini-value metric-value">
                {{ card.value }}<span class="feature-mini-unit">{{ card.unit }}</span>
              </div>
            </div>
          </div>

          <el-alert :title="result.message" type="info" :closable="false" show-icon />
        </div>

        <el-empty v-else description="上传矾花图像后点击「开始评估」" class="glass-card is-static empty-card" />
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.form-card {
  padding: 20px 22px;
}

.preview-image {
  max-width: 100%;
  max-height: 220px;
  border-radius: 8px;
  object-fit: contain;
}

.upload-icon {
  color: var(--wq-cyan);
}

.upload-tip {
  font-size: 12px;
  color: var(--wq-text-secondary);
  margin-top: 6px;
}

.upload-form {
  margin-top: 16px;
}

.context-collapse {
  border: none;
  margin-bottom: 4px;
}

.result-area {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.result-card {
  padding: 20px 22px;
}

.state-row {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  align-items: center;
  margin-bottom: 18px;
}

.state-label {
  font-size: 12px;
  color: var(--wq-text-secondary);
  margin-bottom: 8px;
}

.state-tag {
  font-size: 16px;
  padding: 0 18px;
}

.state-value {
  font-size: 34px;
  line-height: 1;
}

.state-unit {
  font-size: 12px;
}

.quality-progress {
  margin-bottom: 18px;
}

.quality-text {
  font-size: 12px;
  color: var(--wq-text-secondary);
  margin-left: 8px;
  white-space: nowrap;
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
  padding: 14px 16px;
  text-align: center;
}

.feature-mini-label {
  font-size: 12px;
  color: var(--wq-text-secondary);
}

.feature-mini-value {
  font-size: 24px;
  margin-top: 6px;
}

.feature-mini-unit {
  font-size: 11px;
  margin-left: 2px;
}

.empty-card {
  padding: 60px 0;
  width: 100%;
}
</style>
