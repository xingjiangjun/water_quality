<script setup lang="ts">
/**
 * 图像数据线编排：特征流水线 → 服务器批量抽帧 → 视频管理 → 抽帧预览。
 * 各子卡片自管其后台任务轮询，本组件只持有共享的视频列表与当前选中视频。
 */
import { onMounted, ref } from 'vue'
import { listVideos } from '@/api/videos'
import type { VideoInfo } from '@/types/video'
import FeaturePipelineCard from './floc/FeaturePipelineCard.vue'
import BatchExtractCard from './floc/BatchExtractCard.vue'
import VideoTable from './floc/VideoTable.vue'
import FramePreviewGrid from './floc/FramePreviewGrid.vue'

const videos = ref<VideoInfo[]>([])
const loading = ref(true)

// 当前在「抽帧预览」卡片中展开的视频；frameToken 变化强制 FramePreviewGrid 重新拉取
const selectedVideo = ref<VideoInfo | null>(null)
const frameToken = ref(0)

async function refresh() {
  loading.value = true
  try {
    videos.value = await listVideos()
    // 选中的视频若已被删除，自动收起预览
    if (selectedVideo.value && !videos.value.some((v) => v.video_id === selectedVideo.value!.video_id)) {
      selectedVideo.value = null
    }
  } finally {
    loading.value = false
  }
}

function onShowFrames(video: VideoInfo) {
  selectedVideo.value = video
  frameToken.value += 1
}

onMounted(refresh)
</script>

<template>
  <div>
    <FeaturePipelineCard />

    <BatchExtractCard @done="refresh" />

    <VideoTable :videos="videos" :loading="loading" @refresh="refresh" @show-frames="onShowFrames" />

    <FramePreviewGrid
      v-if="selectedVideo"
      :key="`${selectedVideo.video_id}-${frameToken}`"
      :video="selectedVideo"
      @close="selectedVideo = null"
      @changed="refresh"
    />
  </div>
</template>
