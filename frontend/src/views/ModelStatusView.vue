<script setup lang="ts">
import { onMounted, ref } from 'vue'
import dayjs from 'dayjs'
import PageHeader from '@/components/common/PageHeader.vue'
import { fetchModelStatus } from '@/api/datasets'
import type { ModelStatus } from '@/types/dataset'

const models = ref<ModelStatus[]>([])
const loading = ref(true)

onMounted(async () => {
  try {
    models.value = await fetchModelStatus()
  } finally {
    loading.value = false
  }
})

function statusConfig(status: string) {
  if (status === 'mock_running') return { type: 'success' as const, label: 'Mock 运行中' }
  if (status === 'planned') return { type: 'info' as const, label: '规划中' }
  return { type: 'warning' as const, label: status }
}
</script>

<template>
  <div>
    <PageHeader
      title="模型状态"
      description="当前所有模型均为 mock 占位实现，用于验证 API 契约与页面流程，后续将替换为真实模型。"
    />

    <div class="model-grid" v-loading="loading">
      <div v-for="model in models" :key="model.model_name" class="glass-card model-card">
        <div class="model-head">
          <span class="model-name">{{ model.model_name }}</span>
          <el-tag :type="statusConfig(model.status).type" effect="dark" size="small">
            {{ statusConfig(model.status).label }}
          </el-tag>
        </div>
        <div class="model-type">{{ model.model_type }}</div>
        <el-descriptions :column="1" size="small" class="model-desc">
          <el-descriptions-item label="版本">{{ model.version }}</el-descriptions-item>
          <el-descriptions-item label="更新时间">
            {{ model.last_updated !== '-' ? dayjs(model.last_updated).format('YYYY-MM-DD HH:mm') : '—' }}
          </el-descriptions-item>
          <el-descriptions-item label="输入">{{ model.input_schema }}</el-descriptions-item>
          <el-descriptions-item label="输出">{{ model.output_schema }}</el-descriptions-item>
        </el-descriptions>
        <el-alert :title="model.notes" type="info" :closable="false" class="model-note" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.model-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 16px;
  min-height: 200px;
}

.model-card {
  padding: 20px 22px;
}

.model-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.model-name {
  font-family: monospace;
  font-size: 15px;
  font-weight: 700;
  color: var(--wq-cyan);
}

.model-type {
  margin: 8px 0 12px;
  font-size: 13px;
  color: var(--wq-text-secondary);
}

.model-note {
  margin-top: 12px;
}
</style>
