<script setup lang="ts">
/** 服务器视频目录浏览器：仅在 VIDEO_SOURCE_DIRS 白名单根目录内浏览。 */
import { ref, watch } from 'vue'
import { ArrowUp, FolderOpened } from '@element-plus/icons-vue'
import { browseDir } from '@/api/videos'
import type { BrowseResult } from '@/api/videos'

const props = defineProps<{ modelValue: boolean; initialPath?: string }>()
const emit = defineEmits<{
  (e: 'update:modelValue', open: boolean): void
  (e: 'select', path: string): void
}>()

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

// 打开时从已选目录（或根列表）开始浏览
watch(
  () => props.modelValue,
  (open) => {
    if (open) navigate(props.initialPath || '')
  }
)

function close() {
  emit('update:modelValue', false)
}

function pickCurrent() {
  if (browse.value && !browse.value.is_root_list) {
    emit('select', browse.value.path)
    close()
  }
}
</script>

<template>
  <el-dialog :model-value="modelValue" title="选择视频目录" width="600px" top="6vh" append-to-body @update:model-value="close">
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
        <span class="browse-path">
          {{ browse?.is_root_list ? '允许的视频根目录（VIDEO_SOURCE_DIRS）' : browse?.path }}
        </span>
      </div>
      <div class="browse-list">
        <div v-for="d in browse?.dirs ?? []" :key="d.path" class="browse-item" @click="navigate(d.path)">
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
      <el-button @click="close">取消</el-button>
      <el-button type="primary" :disabled="!(browse?.video_count)" @click="pickCurrent">选择此目录</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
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
</style>
