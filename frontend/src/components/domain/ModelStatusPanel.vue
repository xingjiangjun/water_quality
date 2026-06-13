<script setup lang="ts">
import { onMounted, ref } from 'vue'
import dayjs from 'dayjs'
import { ElMessage } from 'element-plus'
import { fetchModelStatus, setActiveModel } from '@/api/datasets'
import type { ModelStatus } from '@/types/dataset'

const models = ref<ModelStatus[]>([])
const loading = ref(true)
const switching = ref('')

onMounted(async () => {
  try {
    models.value = await fetchModelStatus()
  } finally {
    loading.value = false
  }
})

async function activate(model: ModelStatus) {
  switching.value = model.model_name
  try {
    models.value = await setActiveModel(model.task, model.model_name)
    ElMessage.success(`已将「${model.task_title}」的当前模型切换为 ${model.model_name}`)
  } catch {
    // 错误已由 http 拦截器统一提示
  } finally {
    switching.value = ''
  }
}

function statusConfig(status: string) {
  if (status === 'mock_running') return { type: 'success' as const, label: 'Mock 运行中' }
  if (status === 'planned') return { type: 'info' as const, label: '规划中' }
  if (status === 'trained') return { type: 'warning' as const, label: '已训练' }
  return { type: 'warning' as const, label: status }
}
</script>

<template>
  <div>
    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="模型注册表：内置 mock 模型 + 训练页产出的模型。出水浊度模型的激活在「模型训练」页操作。"
      class="status-hint"
    />
    <div class="model-grid" v-loading="loading">
      <div
        v-for="model in models"
        :key="model.model_name"
        class="glass-card model-card"
        :class="{ 'is-active': model.is_active }"
      >
        <div class="model-head">
          <span class="model-name">{{ model.model_name }}</span>
          <div class="model-tags">
            <el-tag v-if="model.is_active" type="warning" effect="dark" size="small">当前使用</el-tag>
            <el-tag :type="statusConfig(model.status).type" effect="dark" size="small">
              {{ statusConfig(model.status).label }}
            </el-tag>
          </div>
        </div>
        <div class="model-type">
          <el-tag size="small" effect="plain" type="info">{{ model.task_title }}</el-tag>
          <span class="model-type-text">{{ model.model_type }}</span>
        </div>
        <el-descriptions :column="1" size="small" class="model-desc">
          <el-descriptions-item label="版本">{{ model.version }}</el-descriptions-item>
          <el-descriptions-item label="更新时间">
            {{ model.last_updated !== '-' ? dayjs(model.last_updated).format('YYYY-MM-DD HH:mm') : '—' }}
          </el-descriptions-item>
          <el-descriptions-item label="输入">{{ model.input_schema }}</el-descriptions-item>
          <el-descriptions-item label="输出">{{ model.output_schema }}</el-descriptions-item>
        </el-descriptions>
        <el-alert :title="model.notes" type="info" :closable="false" class="model-note" />
        <el-button
          v-if="model.selectable && !model.is_active"
          type="primary"
          plain
          class="model-activate"
          :loading="switching === model.model_name"
          @click="activate(model)"
        >
          设为当前模型
        </el-button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.status-hint {
  margin-bottom: 14px;
}

.model-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 16px;
  min-height: 200px;
}

.model-card {
  padding: 20px 22px;
  display: flex;
  flex-direction: column;
}

.model-card.is-active {
  border-color: rgba(230, 162, 60, 0.55);
  box-shadow: 0 0 18px rgba(230, 162, 60, 0.12);
}

.model-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.model-tags {
  display: flex;
  gap: 6px;
}

.model-name {
  font-family: monospace;
  font-size: 15px;
  font-weight: 700;
  color: var(--wq-cyan);
}

.model-type {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 10px 0 12px;
}

.model-type-text {
  font-size: 13px;
  color: var(--wq-text-secondary);
}

.model-note {
  margin-top: 12px;
}

.model-activate {
  margin-top: 12px;
  align-self: flex-end;
}
</style>
