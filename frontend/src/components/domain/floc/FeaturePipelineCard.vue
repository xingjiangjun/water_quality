<script setup lang="ts">
import TrainingTableExport from "../TrainingTableExport.vue"
import { nextTick } from "vue"
const exporter = ref<InstanceType<typeof TrainingTableExport> | null>(null)
/** 图像特征流水线：阶段总览 + 特征提取/滞后对齐 → 输出 train_image_forward。 */
import { onBeforeUnmount, onMounted, ref } from 'vue'
import dayjs from 'dayjs'
import { ElMessage } from 'element-plus'
import { Loading, MagicStick } from '@element-plus/icons-vue'
import {
  fetchImagePipelineLastRun,
  fetchImagePipelineStatus,
  runImagePipeline
} from '@/api/videos'
import type { ImagePipelineReport } from '@/api/videos'

const stages = [
  { title: '视频抽帧', desc: '按间隔抽帧并分配绝对时间戳', icon: '🎞', enabled: true },
  { title: '质量筛查', desc: '模糊、过曝、过暗自动检测', icon: '🔍', enabled: true },
  { title: '特征提取', desc: '矾花数量/面积/纹理/边缘等', icon: '🧮', enabled: true },
  { title: '滞后对齐', desc: 'τ 对齐 τ + 24 min 出水浊度', icon: '⏱', enabled: true },
  { title: '输出训练表', desc: '生成多模态训练集', icon: '📤', enabled: true }
]

const imageReport = ref<ImagePipelineReport | null>(null)
const imageRunning = ref(false)
const imageProgress = ref<{ current: number; total: number; message: string } | null>(null)
let imagePoll: number | null = null

function stopImagePoll() {
  if (imagePoll !== null) {
    window.clearInterval(imagePoll)
    imagePoll = null
  }
}

async function pollImageStatus() {
  const s = await fetchImagePipelineStatus()
  if (s.status === 'running') {
    imageRunning.value = true
    imageProgress.value = s.progress
  } else {
    imageRunning.value = false
    imageProgress.value = null
    stopImagePoll()
    if (s.status === 'done' && s.report) {
      imageReport.value = s.report
      ElMessage.success(`生成完成：多模态样本 ${s.report.stats.multimodal_rows ?? 0} 行`)
      await nextTick()
      exporter.value?.open()
    } else if (s.status === 'error') {
      ElMessage.error(`特征提取失败：${s.error}`)
    }
  }
}


async function runFeaturePipeline() {
  try {
    const s = await runImagePipeline()
    imageReport.value = null
    imageRunning.value = true
    imageProgress.value = s.progress
    ElMessage.success('特征提取任务已在后台启动，可自由切换页面')
    stopImagePoll()
    imagePoll = window.setInterval(() => pollImageStatus().catch(() => {}), 2000)
  } catch {
    // 错误已由 http 拦截器统一提示
  }
}

onMounted(async () => {
  const [lastRun, status] = await Promise.all([fetchImagePipelineLastRun(), fetchImagePipelineStatus()])
  imageReport.value = lastRun
  if (status.status === 'running') {
    imageRunning.value = true
    imageProgress.value = status.progress
    imagePoll = window.setInterval(() => pollImageStatus().catch(() => {}), 2000)
  }
})

onBeforeUnmount(stopImagePoll)
</script>

<template>
  <div>
    <div class="stage-grid">
      <div
        v-for="(stage, index) in stages"
        :key="stage.title"
        class="glass-card stage-card"
        :class="{ 'is-enabled': stage.enabled }"
      >
        <div class="stage-index">{{ index + 1 }}</div>
        <el-tag v-if="stage.enabled" type="success" size="small" effect="dark" class="stage-state">已启用</el-tag>
        <el-tag v-else type="info" size="small" effect="plain" class="stage-state">待启用</el-tag>
        <div class="stage-icon">{{ stage.icon }}</div>
        <div class="stage-title">{{ stage.title }}</div>
        <div class="stage-desc">{{ stage.desc }}</div>
      </div>
    </div>

    <div class="glass-card is-static section-card">
      <div class="feat-head">
        <h3 class="card-title feat-title">特征提取与滞后对齐</h3>
        <div class="feat-actions">
          <el-button type="primary" :icon="MagicStick" :loading="imageRunning" @click="runFeaturePipeline">
            {{ imageRunning ? '提取中…' : '提取特征并生成多模态训练集' }}
          </el-button>
          <TrainingTableExport v-if="!imageRunning && imageReport?.stats.multimodal_rows" ref="exporter" task="multimodal" label="导出多模态数据集" />
        </div>
      </div>
      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="融合原水及投药参数、24 分钟后的矾花图像特征和 48 分钟后的实测出水。未匹配的样本不进入多模态训练集。"
        class="hint-alert"
      />
      <div v-if="imageRunning && imageProgress" class="feat-progress">
        <el-icon class="is-loading"><Loading /></el-icon>
        {{ imageProgress.message || '处理中…' }}
        <el-progress
          v-if="imageProgress.total"
          :percentage="Math.round((imageProgress.current / imageProgress.total) * 100)"
          :stroke-width="6"
          class="feat-progress-bar"
        />
      </div>
      <template v-if="imageReport">
        <!-- 处理前后对比漏斗：总帧 → 质量合格 → 有标签训练样本 -->
        <div class="funnel">
          <div class="funnel-stage">
            <div class="funnel-num metric-value">{{ imageReport.stats.total_frames }}</div>
            <div class="funnel-label">抽帧总数</div>
          </div>
          <div class="funnel-arrow">
            <span class="funnel-drop">− {{ imageReport.stats.screening_removed }}</span>
            <span class="funnel-reason">质量筛查剔除</span>
          </div>
          <div class="funnel-stage">
            <div class="funnel-num metric-value">{{ imageReport.stats.passed_frames }}</div>
            <div class="funnel-label">质量合格帧</div>
          </div>
          <div class="funnel-arrow">
            <span class="funnel-drop">− {{ imageReport.stats.unlabeled }}</span>
            <span class="funnel-reason">无出水浊度标签</span>
          </div>
          <div class="funnel-stage funnel-final">
            <div class="funnel-num metric-value">{{ imageReport.stats.multimodal_rows ?? 0 }}</div>
            <div class="funnel-label">已匹配水质的多模态训练样本</div>
          </div>
        </div>

        <div class="feat-detail">
          <span v-if="Object.keys(imageReport.stats.screening_breakdown).length">
            筛查剔除明细：{{ Object.entries(imageReport.stats.screening_breakdown).map(([k, v]) => `${k} ${v}`).join('、') }}
          </span>
          <span class="feat-detail-sep">|</span>
          标签时段
          {{ imageReport.stats.label_start ? dayjs(imageReport.stats.label_start).format('MM-DD HH:mm') : '—' }}
          ~
          {{ imageReport.stats.label_end ? dayjs(imageReport.stats.label_end).format('MM-DD HH:mm') : '—' }}
          （受出水浊度数据覆盖限制）
          <span class="feat-detail-sep">|</span>
          标签出水浊度均值 {{ imageReport.stats.turbidity_mean ?? '—' }} NTU
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.stage-grid {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 12px;
  margin-bottom: 18px;
}

.stage-card {
  position: relative;
  padding: 18px 16px;
  text-align: center;
  opacity: 0.75;
}

.stage-card.is-enabled {
  opacity: 1;
  border-color: rgba(74, 222, 128, 0.45);
}

.stage-index {
  position: absolute;
  top: 10px;
  left: 12px;
  font-size: 12px;
  color: var(--wq-text-secondary);
}

.stage-state {
  position: absolute;
  top: 8px;
  right: 10px;
}

.stage-icon {
  font-size: 26px;
  margin-top: 8px;
}

.stage-title {
  margin-top: 8px;
  font-size: 14px;
  font-weight: 600;
}

.stage-desc {
  margin-top: 6px;
  font-size: 11px;
  color: var(--wq-text-secondary);
  line-height: 1.6;
}

.section-card {
  padding: 18px 20px;
  margin-bottom: 16px;
}

.hint-alert {
  margin-bottom: 14px;
}

.feat-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.feat-title {
  margin-bottom: 12px;
}

.feat-actions {
  display: flex;
  gap: 10px;
}

.feat-progress {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--wq-cyan);
  margin-bottom: 12px;
}

.feat-progress-bar {
  flex: 1;
  max-width: 320px;
}

.funnel {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  flex-wrap: wrap;
}

.funnel-stage {
  min-width: 130px;
  padding: 16px 20px;
  border-radius: 10px;
  background: rgba(13, 30, 58, 0.5);
  border: 1px solid var(--wq-border);
  text-align: center;
}

.funnel-stage.funnel-final {
  border-color: rgba(74, 222, 128, 0.5);
  box-shadow: 0 0 16px rgba(74, 222, 128, 0.12);
}

.funnel-num {
  font-size: 30px;
}

.funnel-label {
  font-size: 12px;
  color: var(--wq-text-secondary);
  margin-top: 4px;
}

.funnel-arrow {
  display: flex;
  flex-direction: column;
  align-items: center;
  color: #e6a23c;
  font-size: 12px;
}

.funnel-drop {
  font-weight: 700;
}

.funnel-reason {
  font-size: 10px;
  color: var(--wq-text-secondary);
}

.funnel-arrow::after {
  content: '→';
  color: var(--wq-text-secondary);
  font-size: 16px;
}

.feat-detail {
  margin-top: 14px;
  font-size: 12px;
  color: var(--wq-text-secondary);
  text-align: center;
}

.feat-detail-sep {
  margin: 0 8px;
  opacity: 0.4;
}

@media (max-width: 1100px) {
  .stage-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
