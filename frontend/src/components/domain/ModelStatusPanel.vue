<script setup lang="ts">
import { onMounted, ref } from 'vue'
import dayjs from 'dayjs'
import { fetchModelStatus } from '@/api/datasets'
import type { ModelExperimentRow, ModelSlot } from '@/types/dataset'

const slots = ref<ModelSlot[]>([])
const experiments = ref<ModelExperimentRow[]>([])
const loading = ref(true)

onMounted(async () => {
  try {
    const data = await fetchModelStatus()
    slots.value = data.slots.filter(s => ['dosage_forward', 'multimodal'].includes(s.task))
    experiments.value = data.experiments.filter(e => ['dosage_forward', 'multimodal'].includes(e.target_task))
  } finally {
    loading.value = false
  }
})

function datasetTag(name: string): { label: string; type: 'primary' | 'success' | 'warning' } {
  if (name === 'train_image_forward') return { label: '图像', type: 'success' }
  if (name === 'train_multimodal' || name.startsWith('saved_multimodal__')) return { label: '多模态', type: 'warning' }
  return { label: '表格', type: 'primary' }
}
</script>

<template>
  <div v-loading="loading">
    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="各使用页面均由训练并激活的真实模型驱动；未激活时对应页面会提示先去「模型训练」激活模型。"
      class="status-hint"
    />

    <!-- 三个使用槽位的当前激活模型 -->
    <div class="slot-grid">
      <div
        v-for="slot in slots"
        :key="slot.task"
        class="glass-card slot-card"
        :class="{ 'is-empty': !slot.active }"
      >
        <div class="slot-head">
          <span class="slot-title">{{ slot.title }}</span>
          <el-tag :type="slot.active ? 'success' : 'info'" size="small" effect="dark">
            {{ slot.active ? '已激活' : '未激活' }}
          </el-tag>
        </div>
        <div class="slot-uses">{{ slot.uses }}</div>
        <template v-if="slot.active">
          <div class="slot-model">{{ slot.active.name }}</div>
          <div class="slot-meta">
            {{ slot.active.algorithm_label }} · 测试 MAE
            <span class="slot-mae metric-value">{{ slot.active.test_mae }}</span>
            · {{ dayjs(slot.active.created_at).format('MM-DD HH:mm') }}
          </div>
        </template>
        <div v-else class="slot-empty-hint">请在「模型训练」用 {{ slot.dataset }} 训练并激活一个模型</div>
      </div>
    </div>

    <!-- 全部训练实验 -->
    <div class="glass-card is-static section-card">
      <h3 class="card-title">全部训练实验（{{ experiments.length }}）</h3>
      <el-table :data="experiments" size="small" :empty-text="'尚无训练实验，去「模型训练」训练'">
        <el-table-column label="实验" min-width="160">
          <template #default="{ row }">
            <span class="exp-name">{{ row.name }}</span>
          </template>
        </el-table-column>
        <el-table-column label="数据线" width="90">
          <template #default="{ row }">
            <el-tag size="small" effect="plain" :type="datasetTag(row.dataset_name).type">
              {{ datasetTag(row.dataset_name).label }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="algorithm_label" label="算法" width="130" />
        <el-table-column label="测试 MAE" width="100">
          <template #default="{ row }"><span class="metric-cell">{{ row.test_mae }}</span></template>
        </el-table-column>
        <el-table-column label="RMSE" width="100">
          <template #default="{ row }">{{ row.test_rmse }}</template>
        </el-table-column>
        <el-table-column label="训练时间">
          <template #default="{ row }">{{ dayjs(row.created_at).format('YYYY-MM-DD HH:mm') }}</template>
        </el-table-column>
      </el-table>
      <div class="status-foot">激活/对比在「模型训练」页操作。</div>
    </div>
  </div>
</template>

<style scoped>
.status-hint {
  margin-bottom: 14px;
}

.slot-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 16px;
  margin-bottom: 16px;
}

.slot-card {
  padding: 18px 20px;
}

.slot-card.is-empty {
  opacity: 0.85;
}

.slot-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.slot-title {
  font-size: 15px;
  font-weight: 700;
}

.slot-uses {
  font-size: 12px;
  color: var(--wq-text-secondary);
  margin: 8px 0 12px;
  line-height: 1.6;
}

.slot-model {
  font-size: 16px;
  font-weight: 700;
  color: var(--wq-cyan);
}

.slot-meta {
  font-size: 12px;
  color: var(--wq-text-secondary);
  margin-top: 4px;
}

.slot-mae {
  font-size: 14px;
}

.slot-empty-hint {
  font-size: 12px;
  color: #e6a23c;
}

.section-card {
  padding: 18px 20px;
}

.exp-name {
  font-size: 13px;
}

.metric-cell {
  color: var(--wq-cyan);
  font-weight: 700;
}

.status-foot {
  margin-top: 10px;
  font-size: 12px;
  color: var(--wq-text-secondary);
}
</style>
