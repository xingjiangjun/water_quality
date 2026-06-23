<script setup lang="ts">
/** 矾花视频管理：网页上传、视频列表、抽帧对话框、删除。 */
import { computed, reactive, ref } from 'vue'
import dayjs from 'dayjs'
import { ElMessage, ElMessageBox, type UploadRequestOptions } from 'element-plus'
import { ArrowDown, Picture, Scissor, UploadFilled } from '@element-plus/icons-vue'
import { deleteVideo, deleteVideoFileOnly, extractFrames, uploadVideo } from '@/api/videos'
import type { VideoInfo } from '@/types/video'

const props = defineProps<{ videos: VideoInfo[]; loading: boolean }>()
const emit = defineEmits<{
  (e: 'refresh'): void
  (e: 'show-frames', video: VideoInfo): void
}>()

const uploading = ref(false)
const uploadPercent = ref(0)
const extracting = ref('')

// 视频表分页（默认 10/页）
const videoPage = ref(1)
const videoPageSize = ref(10)
const pagedVideos = computed(() =>
  props.videos.slice((videoPage.value - 1) * videoPageSize.value, videoPage.value * videoPageSize.value)
)

const extractDialog = ref(false)
const extractForm = reactive({
  video: null as VideoInfo | null,
  start_time: '',
  interval_seconds: 60,
  camera_id: 'CAM-01'
})

async function handleUpload(options: UploadRequestOptions) {
  uploading.value = true
  uploadPercent.value = 0
  try {
    const info = await uploadVideo(options.file, (percent) => {
      uploadPercent.value = percent
    })
    ElMessage.success(`视频已上传：${info.name}`)
    emit('refresh')
  } catch {
    // 错误已由 http 拦截器统一提示
  } finally {
    uploading.value = false
  }
}

function openExtract(video: VideoInfo) {
  extractForm.video = video
  extractForm.start_time = video.start_time ?? video.guessed_start_time ?? dayjs().format('YYYY-MM-DDTHH:mm:ss')
  extractForm.interval_seconds = video.interval_seconds ?? 300
  extractForm.camera_id = video.camera_id ?? 'CAM-01'
  extractDialog.value = true
}

async function runExtract() {
  const video = extractForm.video
  if (!video || !extractForm.start_time) {
    ElMessage.warning('请先确认视频起始时间')
    return
  }
  extracting.value = video.video_id
  extractDialog.value = false
  try {
    const result = await extractFrames(video.video_id, {
      start_time: extractForm.start_time,
      interval_seconds: extractForm.interval_seconds,
      camera_id: extractForm.camera_id
    })
    ElMessage.success(`抽帧完成：${result.frame_count} 帧`)
    emit('refresh')
    emit('show-frames', video)
  } catch {
    // 错误已由 http 拦截器统一提示
  } finally {
    extracting.value = ''
  }
}

async function handleDelete(video: VideoInfo, mode: 'file' | 'all') {
  const message =
    mode === 'file'
      ? `确定删除「${video.name}」的原片以释放磁盘空间？已抽取的 ${video.frame_count} 张帧及时间信息将保留，但之后无法再重新抽帧。`
      : `确定彻底删除「${video.name}」？原片与全部 ${video.frame_count} 张抽帧都会被删除，不可恢复。`
  try {
    await ElMessageBox.confirm(message, mode === 'file' ? '删除原片（保留帧）' : '全部删除', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    if (mode === 'file') {
      await deleteVideoFileOnly(video.video_id)
      ElMessage.success('原片已删除，抽帧已保留')
    } else {
      await deleteVideo(video.video_id)
      ElMessage.success('已全部删除')
    }
    emit('refresh')
  } catch {
    // 错误已由 http 拦截器统一提示
  }
}

function formatDuration(seconds: number) {
  return `${Math.round(seconds / 60)} 分钟`
}

function formatSize(bytes: number) {
  return bytes > 1024 ** 3 ? `${(bytes / 1024 ** 3).toFixed(1)} GB` : `${Math.round(bytes / 1024 ** 2)} MB`
}
</script>

<template>
  <div class="glass-card is-static section-card" v-loading="loading">
    <h3 class="card-title">矾花视频管理</h3>
    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="GB 级视频支持网页上传（带进度条）；服务器本机也可直接拷贝到 backend/storage/floc_videos/ 目录，刷新自动识别。文件名形如 video_20250908_222010 时起始时间自动解析；相机画面时钟与文件名时间可能有约 1 分钟偏差，抽帧前可在对话框中修正。"
      class="hint-alert"
    />

    <el-upload
      drag
      :show-file-list="false"
      :disabled="uploading"
      accept=".mp4,.avi,.mov,.mkv"
      :http-request="handleUpload"
      class="video-upload"
    >
      <el-icon class="upload-icon" :size="32"><UploadFilled /></el-icon>
      <div class="el-upload__text">
        {{ uploading ? `上传中… ${uploadPercent}%` : '拖拽视频到此处，或点击上传' }}
      </div>
      <el-progress
        v-if="uploading"
        :percentage="uploadPercent"
        :stroke-width="8"
        striped
        striped-flow
        class="upload-progress"
      />
    </el-upload>

    <el-table :data="pagedVideos" size="small" class="video-table">
      <el-table-column prop="name" label="文件名" min-width="220" />
      <el-table-column label="时长" width="90">
        <template #default="{ row }">{{ formatDuration(row.duration_seconds) }}</template>
      </el-table-column>
      <el-table-column label="分辨率" width="110">
        <template #default="{ row }">{{ row.width }}×{{ row.height }}</template>
      </el-table-column>
      <el-table-column label="大小" width="90">
        <template #default="{ row }">{{ formatSize(row.size_bytes) }}</template>
      </el-table-column>
      <el-table-column label="起始时间" width="160">
        <template #default="{ row }">
          {{ row.start_time ?? row.guessed_start_time ?? '未知' }}
        </template>
      </el-table-column>
      <el-table-column label="已抽帧" width="110">
        <template #default="{ row }">
          <el-tag v-if="row.frame_count > 0" type="success" size="small" effect="plain">
            {{ row.frame_count }} 帧{{ row.passed_count != null ? ` / 合格 ${row.passed_count}` : '' }}
          </el-tag>
          <span v-else class="muted">—</span>
        </template>
      </el-table-column>
      <el-table-column label="原片" width="90">
        <template #default="{ row }">
          <el-tag v-if="row.file_deleted" type="info" size="small" effect="plain">已删除</el-tag>
          <el-tag v-else type="success" size="small" effect="plain">在库</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="250" fixed="right">
        <template #default="{ row }">
          <el-button
            type="primary"
            size="small"
            :icon="Scissor"
            :disabled="row.file_deleted"
            :loading="extracting === row.video_id"
            @click="openExtract(row)"
          >
            抽帧
          </el-button>
          <el-button size="small" :icon="Picture" :disabled="row.frame_count === 0" @click="emit('show-frames', row)">
            查看帧
          </el-button>
          <el-dropdown trigger="click" class="delete-dropdown">
            <el-button type="danger" size="small" plain>
              删除<el-icon class="el-icon--right"><ArrowDown /></el-icon>
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item
                  :disabled="row.file_deleted || row.frame_count === 0"
                  @click="handleDelete(row, 'file')"
                >
                  仅删原片（保留帧，腾空间）
                </el-dropdown-item>
                <el-dropdown-item @click="handleDelete(row, 'all')">全部删除（含抽帧）</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </template>
      </el-table-column>
    </el-table>
    <el-pagination
      v-if="videos.length > videoPageSize"
      v-model:current-page="videoPage"
      v-model:page-size="videoPageSize"
      :total="videos.length"
      :page-sizes="[10, 20, 50, 100]"
      layout="total, sizes, prev, pager, next, jumper"
      size="small"
      class="table-pagination"
    />

    <el-dialog v-model="extractDialog" title="视频抽帧" width="460px" append-to-body>
      <el-form label-width="110px">
        <el-form-item label="视频">
          <span class="dialog-video-name">{{ extractForm.video?.name }}</span>
        </el-form-item>
        <el-form-item label="起始时间" required>
          <el-date-picker
            v-model="extractForm.start_time"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ss"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item label="抽帧间隔">
          <el-input-number v-model="extractForm.interval_seconds" :min="1" :max="3600" style="width: 100%">
            <template #suffix>秒</template>
          </el-input-number>
        </el-form-item>
        <el-form-item label="相机编号">
          <el-input v-model="extractForm.camera_id" />
        </el-form-item>
      </el-form>
      <div class="dialog-hint">
        每帧时间戳 = 起始时间 + 帧序号 × 间隔。如画面 OSD 时钟与文件名时间有偏差，请按画面时钟修正起始时间。
        重新抽帧会覆盖该视频已有的帧。
      </div>
      <template #footer>
        <el-button @click="extractDialog = false">取消</el-button>
        <el-button type="primary" @click="runExtract">开始抽帧</el-button>
      </template>
    </el-dialog>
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

.video-upload :deep(.el-upload-dragger) {
  padding: 14px 0;
}

.upload-progress {
  width: 70%;
  margin: 10px auto 0;
}

.upload-icon {
  color: var(--wq-cyan);
}

.video-table {
  margin-top: 14px;
}

.table-pagination {
  margin-top: 14px;
  justify-content: flex-end;
}

.muted {
  color: var(--wq-text-secondary);
}

.delete-dropdown {
  margin-left: 10px;
  vertical-align: middle;
}

.dialog-video-name {
  font-family: monospace;
  font-size: 13px;
}

.dialog-hint {
  font-size: 11px;
  color: var(--wq-text-secondary);
  line-height: 1.7;
}
</style>
