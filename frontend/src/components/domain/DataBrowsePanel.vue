<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchMockSensorRecords } from '@/api/datasets'
import type { SensorRecord } from '@/types/dataset'
import { formatBeijingTime } from '@/utils/time'

const sensorRecords = ref<SensorRecord[]>([])
const dataSource = ref('mock')
const loading = ref(true)

onMounted(async () => {
  try {
    const data = await fetchMockSensorRecords(30)
    sensorRecords.value = [...data.records].reverse()
    dataSource.value = data.data_source
  } finally {
    loading.value = false
  }
})

function formatTime(value: string) {
  return formatBeijingTime(value, 'MM-DD HH:mm')
}

function mockAction(name: string) {
  ElMessage.info(`「${name}」为原型演示功能，正式版本将支持实际数据导入导出。`)
}

// 矾花图像元数据（mock 展示）
const imageMeta = [
  { image_id: 'floc-20260611-0810', image_time: '2026-06-11 08:10', camera_id: 'CAM-01', camera_position: '絮凝池末端', quality_label: '清晰', remark: '' },
  { image_id: 'floc-20260611-0815', image_time: '2026-06-11 08:15', camera_id: 'CAM-01', camera_position: '絮凝池末端', quality_label: '清晰', remark: '' },
  { image_id: 'floc-20260611-0820', image_time: '2026-06-11 08:20', camera_id: 'CAM-02', camera_position: '絮凝池中段', quality_label: '轻微气泡', remark: '补光灯波动' },
  { image_id: 'floc-20260611-0825', image_time: '2026-06-11 08:25', camera_id: 'CAM-01', camera_position: '絮凝池末端', quality_label: '清晰', remark: '' },
  { image_id: 'floc-20260611-0826', image_time: '2026-06-11 08:26', camera_id: 'CAM-01', camera_position: '絮凝池末端', quality_label: '模糊', remark: '异常工况加密采集' }
]

// 化验数据、运行操作事件暂未接入真实数据，先隐藏；有数据后取消注释恢复。
// const operationEvents = [
//   { event_time: '...', event_type: '调药', event_description: '...', operator_action: '...', affected_device: '...', operator: '...' },
// ]
// const labChecks = [
//   { sample_time: '...', lab_turbidity: 0.38, lab_ph: 7.35, lab_temperature: 16.4, alkalinity: 86.2, remark: '' },
// ]
</script>

<template>
  <div>
    <div class="panel-toolbar">
      <span class="panel-desc">合并数据来自数据处理流水线的输出；运行事件与化验数据暂为 mock，待向水厂收集。</span>
      <div>
        <el-button size="small" @click="mockAction('导入数据')">导入数据</el-button>
        <el-button size="small" @click="mockAction('下载导入模板')">下载导入模板</el-button>
      </div>
    </div>

    <div class="glass-card is-static section-card" v-loading="loading">
      <h3 class="card-title">
        分钟级合并数据（merged_sensor ·
        <el-tag :type="dataSource === 'real' ? 'success' : 'info'" size="small" effect="dark">
          {{ dataSource === 'real' ? '真实数据' : 'mock' }}
        </el-tag>
        ）
      </h3>
      <el-table :data="sensorRecords" size="small" height="320">
        <el-table-column label="时间" width="110">
          <template #default="{ row }">{{ formatTime(row.timestamp) }}</template>
        </el-table-column>
        <el-table-column label="原水浊度 NTU" width="120">
          <template #default="{ row }">{{ row.raw_turbidity?.toFixed(4) }}</template>
        </el-table-column>
        <el-table-column label="水温 ℃（日）" width="110">
          <template #default="{ row }">{{ row.raw_temperature ?? '—' }}</template>
        </el-table-column>
        <el-table-column label="原水 pH" width="90">
          <template #default="{ row }">{{ row.raw_ph?.toFixed(2) }}</template>
        </el-table-column>
        <el-table-column label="西池流量 m³/h" width="125">
          <template #default="{ row }">{{ row.flow_rate?.toFixed(0) }}</template>
        </el-table-column>
        <el-table-column label="泵流量 dm³/min" width="130">
          <template #default="{ row }">{{ row.pac_pump_rate?.toFixed(2) }}</template>
        </el-table-column>
        <el-table-column label="折算指标 kg/kt" width="130">
          <template #default="{ row }">{{ row.coagulant_dosage_kg_per_kt?.toFixed(1) }}</template>
        </el-table-column>
        <el-table-column label="当期指标 kg/kt" width="130">
          <template #default="{ row }">{{ row.dosing_index_kg_per_kt ?? '—' }}</template>
        </el-table-column>
        <el-table-column label="澄清池浊度 NTU" width="135">
          <template #default="{ row }">{{ row.clarifier_turbidity?.toFixed(4) ?? '—' }}</template>
        </el-table-column>
        <el-table-column label="二期西出水浊度 NTU">
          <template #default="{ row }">{{ row.effluent_turbidity?.toFixed(4) }}</template>
        </el-table-column>
      </el-table>
    </div>

    <div class="glass-card is-static section-card">
      <h3 class="card-title">矾花图像元数据（floc_image_raw · mock）</h3>
      <el-table :data="imageMeta" size="small">
        <el-table-column prop="image_id" label="图像编号" width="190" />
        <el-table-column prop="image_time" label="采集时间" width="150" />
        <el-table-column prop="camera_id" label="相机" width="90" />
        <el-table-column prop="camera_position" label="位置" />
        <el-table-column prop="quality_label" label="质量标注" width="100" />
      </el-table>
    </div>

    <!-- 化验数据、运行操作事件暂未接入真实数据，先隐藏；有数据后恢复（见 labChecks / operationEvents）。 -->
  </div>
</template>

<style scoped>
.section-card {
  padding: 18px 20px;
  margin-bottom: 16px;
}

.panel-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 14px;
}

.panel-desc {
  font-size: 12px;
  color: var(--wq-text-secondary);
}
</style>
