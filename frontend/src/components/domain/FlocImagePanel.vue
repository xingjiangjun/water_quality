<script setup lang="ts">
/** 图像数据处理：抽帧 → 质量筛查 → 特征提取 → 滞后对齐 → 输出训练集。 */
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import dayjs from 'dayjs'
import { ElMessage, ElMessageBox, type UploadRequestOptions } from 'element-plus'
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Close,
  Download,
  FolderOpened,
  Loading,
  MagicStick,
  Picture,
  Scissor,
  Search,
  UploadFilled
} from '@element-plus/icons-vue'
import {
  deleteVideo,
  deleteVideoFileOnly,
  extractFrames,
  browseDir,
  fetchBatchExtractStatus,
  fetchImagePipelineLastRun,
  fetchImagePipelineStatus,
  frameUrl,
  imageDatasetUrl,
  listFrames,
  listVideos,
  runImagePipeline,
  screenFrames,
  startBatchExtract,
  uploadVideo
} from '@/api/videos'
import type { BrowseResult, ImagePipelineReport } from '@/api/videos'
import type { FrameInfo, VideoInfo } from '@/types/video'

const stages = [
  { title: '视频抽帧', desc: '按间隔抽帧并分配绝对时间戳', icon: '🎞', enabled: true },
  { title: '质量筛查', desc: '模糊、过曝、过暗自动检测', icon: '🔍', enabled: true },
  { title: '特征提取', desc: '矾花数量/面积/纹理/边缘等', icon: '🧮', enabled: true },
  { title: '滞后对齐', desc: 'τ 对齐 τ + 24 min 出水浊度', icon: '⏱', enabled: true },
  { title: '输出训练表', desc: '生成 train_image_forward', icon: '📤', enabled: true }
]

const videos = ref<VideoInfo[]>([])
const loading = ref(true)
const uploading = ref(false)
const uploadPercent = ref(0)
const extracting = ref('')

// 视频表分页（默认 10/页）
const videoPage = ref(1)
const videoPageSize = ref(10)
const pagedVideos = computed(() =>
  videos.value.slice((videoPage.value - 1) * videoPageSize.value, videoPage.value * videoPageSize.value)
)

const selectedVideo = ref<VideoInfo | null>(null)
const frames = ref<FrameInfo[]>([])

// 帧网格分页（默认 10/页）
const framePage = ref(1)
const framePageSize = 10
const pagedFrames = computed(() =>
  frames.value.slice((framePage.value - 1) * framePageSize, framePage.value * framePageSize)
)
const framesLoading = ref(false)

const extractDialog = ref(false)
const extractForm = reactive({
  video: null as VideoInfo | null,
  start_time: '',
  interval_seconds: 60,
  camera_id: 'CAM-01'
})

// 图像特征流水线状态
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
      ElMessage.success(`特征提取完成：训练样本 ${s.report.stats.train_rows} 行`)
    } else if (s.status === 'error') {
      ElMessage.error(`特征提取失败：${s.error}`)
    }
  }
}

function downloadImageDataset() {
  window.open(imageDatasetUrl(), '_blank')
}

async function runFeaturePipeline() {
  try {
    const s = await runImagePipeline()
    imageRunning.value = true
    imageProgress.value = s.progress
    ElMessage.success('特征提取任务已在后台启动，可自由切换页面')
    stopImagePoll()
    imagePoll = window.setInterval(() => pollImageStatus().catch(() => {}), 2000)
  } catch {
    // 错误已由 http 拦截器统一提示
  }
}

// 服务器端批量抽帧
const batchForm = reactive({ source: '', interval_seconds: 300, time_offset: -59, camera_id: 'CAM-01', screen: true })
const batchRunning = ref(false)
const batchProgress = ref<{ current: number; total: number; message: string } | null>(null)
const batchSummary = ref<{ total: number; extracted: number; skipped: number; frames: number } | null>(null)
let batchPoll: number | null = null

// 文件夹浏览器
const browserVisible = ref(false)
const browse = ref<BrowseResult | null>(null)
const browseLoading = ref(false)

async function navigate(path: string | null) {
  browseLoading.value = true
  try {
    browse.value = await browseDir(path ?? '')
  } finally {
    browseLoading.value = false
  }
}

async function openBrowser() {
  browserVisible.value = true
  await navigate(batchForm.source || '')
}

function pickCurrent() {
  if (browse.value) {
    batchForm.source = browse.value.path
    browserVisible.value = false
  }
}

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
      await refresh()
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
  await refresh()
  const [lastRun, status, batchStatus] = await Promise.all([
    fetchImagePipelineLastRun(),
    fetchImagePipelineStatus(),
    fetchBatchExtractStatus()
  ])
  imageReport.value = lastRun
  if (status.status === 'running') {
    imageRunning.value = true
    imageProgress.value = status.progress
    imagePoll = window.setInterval(() => pollImageStatus().catch(() => {}), 2000)
  }
  if (batchStatus.status === 'running') {
    batchRunning.value = true
    batchProgress.value = batchStatus.progress
    batchPoll = window.setInterval(() => pollBatchStatus().catch(() => {}), 2000)
  }
})

onBeforeUnmount(() => {
  stopImagePoll()
  stopBatchPoll()
})

async function refresh() {
  loading.value = true
  try {
    videos.value = await listVideos()
  } finally {
    loading.value = false
  }
}

async function handleUpload(options: UploadRequestOptions) {
  uploading.value = true
  uploadPercent.value = 0
  try {
    const info = await uploadVideo(options.file, (percent) => {
      uploadPercent.value = percent
    })
    ElMessage.success(`视频已上传：${info.name}`)
    await refresh()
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
    await refresh()
    const updated = videos.value.find((v) => v.video_id === video.video_id)
    if (updated) await showFrames(updated)
  } catch {
    // 错误已由 http 拦截器统一提示
  } finally {
    extracting.value = ''
  }
}

async function showFrames(video: VideoInfo) {
  selectedVideo.value = video
  framePage.value = 1
  framesLoading.value = true
  try {
    frames.value = await listFrames(video.video_id)
  } finally {
    framesLoading.value = false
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
      if (selectedVideo.value?.video_id === video.video_id) collapseFrames()
    }
    await refresh()
  } catch {
    // 错误已由 http 拦截器统一提示
  }
}

const screening = ref(false)

async function runScreening() {
  if (!selectedVideo.value) return
  screening.value = true
  try {
    const result = await screenFrames(selectedVideo.value.video_id)
    frames.value = result.frames
    const detail = Object.entries(result.label_counts)
      .map(([label, count]) => `${label} ${count}`)
      .join(' / ')
    ElMessage.success(`质量筛查完成：${detail}`)
    await refresh()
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

function collapseFrames() {
  selectedVideo.value = null
  frames.value = []
}

function formatDuration(seconds: number) {
  return `${Math.round(seconds / 60)} 分钟`
}

function formatSize(bytes: number) {
  return bytes > 1024 ** 3 ? `${(bytes / 1024 ** 3).toFixed(1)} GB` : `${Math.round(bytes / 1024 ** 2)} MB`
}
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
          <el-button
            type="primary"
            :icon="MagicStick"
            :loading="imageRunning"
            @click="runFeaturePipeline"
          >
            {{ imageRunning ? '提取中…' : '提取特征并生成训练集' }}
          </el-button>
          <el-button
            v-if="imageReport && imageReport.stats.train_rows > 0"
            :icon="Download"
            @click="downloadImageDataset"
          >
            下载 train_image_forward
          </el-button>
        </div>
      </div>
      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="对合格帧提取矾花特征（数量/面积/直径/纹理/边缘等），按帧时刻 τ 对齐 τ + 24 min 出水浊度，生成图像训练集。出水浊度标签直接取自水质表，不依赖投药量表——水质表覆盖时段越长，可用样本越多。"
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
            <div class="funnel-num metric-value">{{ imageReport.stats.train_rows }}</div>
            <div class="funnel-label">训练样本</div>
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

    <!-- 服务器端批量抽帧（硬盘插服务器，网页一键批量） -->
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
              <el-button :icon="FolderOpened" @click="openBrowser">浏览</el-button>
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
    </div>

    <!-- 服务器文件夹浏览器 -->
    <el-dialog v-model="browserVisible" title="选择视频目录" width="600px" top="6vh">
      <div v-loading="browseLoading">
        <div class="browse-bar">
          <el-button
            size="small"
            :icon="ArrowUp"
            :disabled="browse?.parent == null"
            @click="navigate(browse?.parent ?? null)"
          >
            上一级
          </el-button>
          <span class="browse-path">{{ browse?.is_root_list ? '允许的视频根目录（VIDEO_SOURCE_DIRS）' : browse?.path }}</span>
        </div>
        <div class="browse-list">
          <div
            v-for="d in browse?.dirs ?? []"
            :key="d.path"
            class="browse-item"
            @click="navigate(d.path)"
          >
            <el-icon class="browse-folder"><FolderOpened /></el-icon>
            <span class="browse-name">{{ d.name }}</span>
            <span v-if="d.video_count" class="browse-vc">{{ d.video_count }} 个视频</span>
          </div>
          <div v-if="(browse?.dirs.length ?? 0) === 0" class="browse-empty">
            {{ browse?.is_root_list ? '未配置可浏览的视频根目录' : '该目录下没有子文件夹' }}
          </div>
        </div>
      </div>
      <template #footer>
        <span class="browse-current">
          {{ browse?.is_root_list ? '请进入某个根目录后选择' : `当前目录：${browse?.path}（${browse?.video_count ?? 0} 个视频）` }}
        </span>
        <el-button @click="browserVisible = false">取消</el-button>
        <el-button type="primary" :disabled="!(browse?.video_count)" @click="pickCurrent">选择此目录</el-button>
      </template>
    </el-dialog>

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
            <el-button
              size="small"
              :icon="Picture"
              :disabled="row.frame_count === 0"
              @click="showFrames(row)"
            >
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
    </div>

    <div v-if="selectedVideo" class="glass-card is-static section-card" v-loading="framesLoading">
      <div class="frames-head">
        <h3 class="card-title frames-title">
          抽帧预览：{{ selectedVideo.name }}
          <span class="frame-meta">
            共 {{ frames.length }} 帧 · 间隔 {{ selectedVideo.interval_seconds }} 秒 · 帧时刻 τ 对应 τ + 24 min 出水浊度
          </span>
        </h3>
        <div class="frames-actions">
          <el-button type="primary" size="small" :icon="Search" :loading="screening" @click="runScreening">
            质量筛查
          </el-button>
          <el-button :icon="Close" size="small" @click="collapseFrames">收起</el-button>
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
    </div>

    <el-dialog v-model="previewVisible" width="68%" top="4vh" :show-close="true" class="frame-dialog">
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

    <el-dialog v-model="extractDialog" title="视频抽帧" width="460px">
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

.browse-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}

.browse-path {
  font-family: monospace;
  font-size: 12px;
  color: var(--wq-cyan);
  word-break: break-all;
}

.browse-list {
  max-height: 50vh;
  overflow-y: auto;
  border: 1px solid var(--wq-border);
  border-radius: 8px;
}

.browse-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  cursor: pointer;
  border-bottom: 1px solid var(--wq-border);
}

.browse-item:hover {
  background: rgba(34, 211, 238, 0.08);
}

.browse-folder {
  color: #facc15;
}

.browse-name {
  flex: 1;
}

.browse-vc {
  font-size: 12px;
  color: #4ade80;
}

.browse-empty {
  padding: 16px;
  text-align: center;
  font-size: 12px;
  color: var(--wq-text-secondary);
}

.browse-current {
  font-size: 12px;
  color: var(--wq-text-secondary);
  margin-right: auto;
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

.delete-dropdown {
  margin-left: 10px;
  vertical-align: middle;
}

.frame-item {
  cursor: pointer;
  position: relative;
}

.frame-quality-tag {
  position: absolute;
  top: 6px;
  right: 6px;
}

.frame-score {
  color: var(--wq-text-secondary);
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

.frame-item:hover .frame-image {
  border-color: var(--wq-border-strong);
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

.frame-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 10px;
}

.frame-item {
  text-align: center;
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

.dialog-video-name {
  font-family: monospace;
  font-size: 13px;
}

.dialog-hint {
  font-size: 11px;
  color: var(--wq-text-secondary);
  line-height: 1.7;
}

@media (max-width: 1100px) {
  .stage-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
