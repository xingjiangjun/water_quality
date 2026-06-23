<script setup lang="ts">
/** 抽帧预览：帧网格 + 质量筛查 + 弹窗逐帧预览。帧时刻 τ 对应 τ + 24 min 出水浊度。 */
import { computed, onMounted, ref } from 'vue'
import dayjs from 'dayjs'
import { ElMessage } from 'element-plus'
import { ArrowLeft, ArrowRight, Close, Search } from '@element-plus/icons-vue'
import { frameUrl, listFrames, screenFrames } from '@/api/videos'
import type { FrameInfo, VideoInfo } from '@/types/video'

const props = defineProps<{ video: VideoInfo }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'changed'): void
}>()

const frames = ref<FrameInfo[]>([])
const framesLoading = ref(false)
const screening = ref(false)

// 帧网格分页（默认 10/页）
const framePage = ref(1)
const framePageSize = 10
const pagedFrames = computed(() =>
  frames.value.slice((framePage.value - 1) * framePageSize, framePage.value * framePageSize)
)

async function loadFrames() {
  framePage.value = 1
  framesLoading.value = true
  try {
    frames.value = await listFrames(props.video.video_id)
  } finally {
    framesLoading.value = false
  }
}

onMounted(loadFrames)

async function runScreening() {
  screening.value = true
  try {
    const result = await screenFrames(props.video.video_id)
    frames.value = result.frames
    const detail = Object.entries(result.label_counts)
      .map(([label, count]) => `${label} ${count}`)
      .join(' / ')
    ElMessage.success(`质量筛查完成：${detail}`)
    emit('changed')
  } catch {
    // 错误已由 http 拦截器统一提示
  } finally {
    screening.value = false
  }
}

function qualityTagType(label?: string) {
  if (label === '合格') return 'success'
  if (label === undefined) return 'info'
  return 'danger'
}

// 弹窗式帧预览（固定尺寸，滚轮不再触发缩放）
const previewIndex = ref<number | null>(null)
const previewVisible = computed({
  get: () => previewIndex.value !== null,
  set: (open: boolean) => {
    if (!open) previewIndex.value = null
  }
})
const currentFrame = computed<FrameInfo | null>(() =>
  previewIndex.value === null ? null : frames.value[previewIndex.value] ?? null
)

function openPreview(index: number) {
  previewIndex.value = index
}

function stepPreview(delta: number) {
  if (previewIndex.value === null) return
  const next = previewIndex.value + delta
  if (next >= 0 && next < frames.value.length) previewIndex.value = next
}
</script>

<template>
  <div class="glass-card is-static section-card" v-loading="framesLoading">
    <div class="frames-head">
      <h3 class="card-title frames-title">
        抽帧预览：{{ video.name }}
        <span class="frame-meta">
          共 {{ frames.length }} 帧 · 间隔 {{ video.interval_seconds }} 秒 · 帧时刻 τ 对应 τ + 24 min 出水浊度
        </span>
      </h3>
      <div class="frames-actions">
        <el-button type="primary" size="small" :icon="Search" :loading="screening" @click="runScreening">
          质量筛查
        </el-button>
        <el-button :icon="Close" size="small" @click="emit('close')">收起</el-button>
      </div>
    </div>
    <div class="frame-grid">
      <div
        v-for="(frame, index) in pagedFrames"
        :key="frame.image_id"
        class="frame-item"
        @click="openPreview((framePage - 1) * framePageSize + index)"
      >
        <el-image :src="frameUrl(frame.video_id, frame.file_name)" fit="cover" lazy class="frame-image" />
        <el-tag
          v-if="frame.quality_label"
          :type="qualityTagType(frame.quality_label)"
          size="small"
          effect="dark"
          class="frame-quality-tag"
        >
          {{ frame.quality_label }}
        </el-tag>
        <div class="frame-caption">
          {{ dayjs(frame.image_time).format('HH:mm:ss') }}
          <span v-if="frame.quality_score != null" class="frame-score">· {{ frame.quality_score.toFixed(2) }}</span>
        </div>
      </div>
    </div>
    <el-pagination
      v-if="frames.length > framePageSize"
      v-model:current-page="framePage"
      :page-size="framePageSize"
      :total="frames.length"
      layout="total, prev, pager, next"
      size="small"
      class="table-pagination"
    />

    <el-dialog v-model="previewVisible" width="68%" top="4vh" :show-close="true" append-to-body class="frame-dialog">
      <template #header>
        <span class="dialog-title">
          {{ currentFrame ? dayjs(currentFrame.image_time).format('YYYY-MM-DD HH:mm:ss') : '' }}
          <span class="dialog-sub" v-if="currentFrame">
            （第 {{ (previewIndex ?? 0) + 1 }} / {{ frames.length }} 帧 · 对应出水时刻
            {{ dayjs(currentFrame.target_time).format('HH:mm:ss') }}）
          </span>
        </span>
      </template>
      <img
        v-if="currentFrame"
        :src="frameUrl(currentFrame.video_id, currentFrame.file_name)"
        class="dialog-image"
        alt="矾花帧"
      />
      <div v-if="currentFrame?.quality_label" class="dialog-quality">
        <el-tag :type="qualityTagType(currentFrame.quality_label)" effect="dark" size="small">
          {{ currentFrame.quality_label }}
        </el-tag>
        <span class="dialog-metrics">
          质量分 {{ currentFrame.quality_score?.toFixed(2) }} · 锐度 {{ currentFrame.sharpness?.toFixed(0) }} ·
          亮度 {{ currentFrame.brightness_mean?.toFixed(0) }}
        </span>
      </div>
      <template #footer>
        <el-button :icon="ArrowLeft" :disabled="(previewIndex ?? 0) <= 0" @click="stepPreview(-1)">
          上一帧
        </el-button>
        <el-button :disabled="(previewIndex ?? 0) >= frames.length - 1" @click="stepPreview(1)">
          下一帧<el-icon class="el-icon--right"><ArrowRight /></el-icon>
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.section-card {
  padding: 18px 20px;
  margin-bottom: 16px;
}

.frames-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.frames-title {
  margin-bottom: 16px;
}

.frame-meta {
  font-size: 12px;
  font-weight: 400;
  color: var(--wq-text-secondary);
  margin-left: 8px;
}

.frames-actions {
  display: flex;
  gap: 8px;
  flex-shrink: 0;
}

.table-pagination {
  margin-top: 14px;
  justify-content: flex-end;
}

.frame-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 10px;
}

.frame-item {
  cursor: pointer;
  position: relative;
  text-align: center;
}

.frame-quality-tag {
  position: absolute;
  top: 6px;
  right: 6px;
}

.frame-score {
  color: var(--wq-text-secondary);
}

.frame-item:hover .frame-image {
  border-color: var(--wq-border-strong);
}

.frame-image {
  width: 100%;
  aspect-ratio: 16/9;
  border-radius: 8px;
  border: 1px solid var(--wq-border);
}

.frame-caption {
  margin-top: 4px;
  font-size: 11px;
  color: var(--wq-text-secondary);
  font-family: monospace;
}

.dialog-quality {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 10px;
}

.dialog-metrics {
  font-size: 12px;
  color: var(--wq-text-secondary);
}

.dialog-title {
  font-family: monospace;
  font-size: 15px;
  color: var(--wq-cyan);
}

.dialog-sub {
  font-family: inherit;
  font-size: 12px;
  color: var(--wq-text-secondary);
}

.dialog-image {
  width: 100%;
  border-radius: 8px;
  display: block;
}
</style>
