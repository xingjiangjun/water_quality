<script setup lang="ts">
/** 服务器端批量抽帧：选服务器目录批量抽帧入库（已抽过的跳过）。 */
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { FolderOpened, Loading, Scissor } from '@element-plus/icons-vue'
import { fetchBatchExtractStatus, startBatchExtract } from '@/api/videos'
import DirectoryBrowserDialog from './DirectoryBrowserDialog.vue'

// 批量抽帧完成后通知父组件刷新视频列表
const emit = defineEmits<{ (e: 'done'): void }>()

const batchForm = reactive({ source: '', interval_seconds: 300, time_offset: -59, camera_id: 'CAM-01', screen: true })
const batchRunning = ref(false)
const batchProgress = ref<{ current: number; total: number; message: string } | null>(null)
const batchSummary = ref<{ total: number; extracted: number; skipped: number; frames: number } | null>(null)
let batchPoll: number | null = null

const browserVisible = ref(false)

function stopBatchPoll() {
  if (batchPoll !== null) {
    window.clearInterval(batchPoll)
    batchPoll = null
  }
}

async function pollBatchStatus() {
  const s = await fetchBatchExtractStatus()
  if (s.status === 'running') {
    batchRunning.value = true
    batchProgress.value = s.progress
  } else {
    batchRunning.value = false
    batchProgress.value = null
    stopBatchPoll()
    if (s.status === 'done' && s.summary) {
      batchSummary.value = s.summary
      ElMessage.success(`批量抽帧完成：抽 ${s.summary.extracted} 个、跳过 ${s.summary.skipped} 个，共 ${s.summary.frames} 帧`)
      emit('done')
    } else if (s.status === 'error') {
      ElMessage.error(`批量抽帧失败：${s.error}`)
    }
  }
}

async function runBatchExtract() {
  if (!batchForm.source) {
    ElMessage.warning('请选择视频源目录')
    return
  }
  try {
    const s = await startBatchExtract({ ...batchForm })
    batchRunning.value = true
    batchProgress.value = s.progress
    ElMessage.success('批量抽帧已在后台启动，可自由切换页面')
    stopBatchPoll()
    batchPoll = window.setInterval(() => pollBatchStatus().catch(() => {}), 2000)
  } catch {
    // 错误已由 http 拦截器统一提示
  }
}

onMounted(async () => {
  const status = await fetchBatchExtractStatus()
  if (status.status === 'running') {
    batchRunning.value = true
    batchProgress.value = status.progress
    batchPoll = window.setInterval(() => pollBatchStatus().catch(() => {}), 2000)
  }
})

onBeforeUnmount(stopBatchPoll)
</script>

<template>
  <div class="glass-card is-static section-card">
    <h3 class="card-title">服务器批量抽帧</h3>
    <el-alert
      type="success"
      :closable="false"
      show-icon
      title="硬盘插到服务器后，把挂载点加入后端 VIDEO_SOURCE_DIRS，这里选目录即可批量抽帧入库，无需上传视频。文件名形如 video_20250908_222010 时自动解析起始时间；已抽过的视频自动跳过。"
      class="hint-alert"
    />
    <el-form inline class="batch-form">
      <el-form-item label="视频源目录">
        <el-input v-model="batchForm.source" readonly style="width: 280px" placeholder="点「浏览」选择服务器目录">
          <template #append>
            <el-button :icon="FolderOpened" @click="browserVisible = true">浏览</el-button>
          </template>
        </el-input>
      </el-form-item>
      <el-form-item label="间隔">
        <el-input-number v-model="batchForm.interval_seconds" :min="1" :max="3600" size="small">
          <template #suffix>秒</template>
        </el-input-number>
      </el-form-item>
      <el-form-item label="时间偏移">
        <el-input-number v-model="batchForm.time_offset" :step="1" size="small">
          <template #suffix>秒</template>
        </el-input-number>
      </el-form-item>
      <el-form-item label="相机号">
        <el-input v-model="batchForm.camera_id" size="small" style="width: 100px" />
      </el-form-item>
      <el-form-item label="顺带筛查">
        <el-switch v-model="batchForm.screen" size="small" />
      </el-form-item>
      <el-form-item>
        <el-button type="primary" :icon="Scissor" :loading="batchRunning" @click="runBatchExtract">
          {{ batchRunning ? '抽帧中…' : '开始批量抽帧' }}
        </el-button>
      </el-form-item>
    </el-form>
    <div v-if="batchRunning && batchProgress" class="feat-progress">
      <el-icon class="is-loading"><Loading /></el-icon>
      {{ batchProgress.message }}（{{ batchProgress.current }}/{{ batchProgress.total }}）
      <el-progress
        v-if="batchProgress.total"
        :percentage="Math.round((batchProgress.current / batchProgress.total) * 100)"
        :stroke-width="6"
        class="feat-progress-bar"
      />
    </div>
    <div v-if="batchSummary && !batchRunning" class="batch-summary">
      上次：抽 {{ batchSummary.extracted }} 个视频、跳过 {{ batchSummary.skipped }} 个，共 {{ batchSummary.frames }} 帧
    </div>

    <DirectoryBrowserDialog
      v-model="browserVisible"
      :initial-path="batchForm.source"
      @select="(p) => (batchForm.source = p)"
    />
  </div>
</template>

<style scoped>
.section-card {
  padding: 18px 20px;
  margin-bottom: 16px;
}

.hint-alert {
  margin-bottom: 14px;
}

.batch-form {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
}

.batch-summary {
  font-size: 12px;
  color: var(--wq-text-secondary);
  margin-top: 8px;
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
</style>
