<script setup lang="ts">
import { onMounted, ref } from 'vue'
import dayjs from 'dayjs'
import { ElMessage } from 'element-plus'
import { fetchMockSensorRecords } from '@/api/datasets'
import type { SensorRecord } from '@/types/dataset'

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
  return dayjs(value).format('MM-DD HH:mm')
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

// 运行操作事件（mock 展示）
const operationEvents = [
  { event_time: '2026-06-11 06:42', event_type: '调药', event_description: '原水浊度上升，人工上调投药量', operator_action: '投药量 18 → 22 mg/L', affected_device: '加药泵 P-101', operator: '张工' },
  { event_time: '2026-06-11 05:30', event_type: '冲洗', event_description: '滤池定时反冲洗', operator_action: '启动反冲洗程序', affected_device: '滤池 F-2', operator: '系统' },
  { event_time: '2026-06-10 22:15', event_type: '检修', event_description: '浊度仪例行校准', operator_action: '出水浊度仪校零', affected_device: '浊度仪 AIT-203', operator: '李工' },
  { event_time: '2026-06-10 18:08', event_type: '异常', event_description: '矾花偏散，加密图像采集', operator_action: '图像采集间隔 5 → 1 min', affected_device: '矾花相机 CAM-01', operator: '王工' }
]

// 化验数据（mock 展示）
const labChecks = [
  { sample_time: '2026-06-11 08:00', lab_turbidity: 0.38, lab_ph: 7.35, lab_temperature: 16.4, alkalinity: 86.2, cod_mn: 2.1, remark: '' },
  { sample_time: '2026-06-11 04:00', lab_turbidity: 0.41, lab_ph: 7.32, lab_temperature: 16.1, alkalinity: 85.7, cod_mn: 2.3, remark: '' },
  { sample_time: '2026-06-11 00:00', lab_turbidity: 0.45, lab_ph: 7.28, lab_temperature: 15.9, alkalinity: 84.9, cod_mn: 2.2, remark: '' },
  { sample_time: '2026-06-10 20:00', lab_turbidity: 0.39, lab_ph: 7.36, lab_temperature: 16.6, alkalinity: 85.3, cod_mn: 2.4, remark: '与在线仪表偏差 0.03 NTU' }
]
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

    <el-row :gutter="16">
      <el-col :span="12">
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
      </el-col>
      <el-col :span="12">
        <div class="glass-card is-static section-card">
          <h3 class="card-title">化验室检测数据（water_quality_lab_check · mock）</h3>
          <el-table :data="labChecks" size="small">
            <el-table-column prop="sample_time" label="采样时间" width="150" />
            <el-table-column prop="lab_turbidity" label="浊度 NTU" width="100" />
            <el-table-column prop="lab_ph" label="pH" width="80" />
            <el-table-column prop="lab_temperature" label="水温 ℃" width="90" />
            <el-table-column prop="alkalinity" label="碱度" width="80" />
            <el-table-column prop="remark" label="备注" />
          </el-table>
        </div>
      </el-col>
    </el-row>

    <div class="glass-card is-static section-card">
      <h3 class="card-title">运行操作事件日志（operation_event_log · mock）</h3>
      <el-table :data="operationEvents" size="small">
        <el-table-column prop="event_time" label="时间" width="150" />
        <el-table-column prop="event_type" label="类型" width="90">
          <template #default="{ row }">
            <el-tag
              size="small"
              effect="dark"
              :type="row.event_type === '异常' ? 'danger' : row.event_type === '调药' ? 'warning' : 'info'"
            >
              {{ row.event_type }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="event_description" label="事件描述" />
        <el-table-column prop="operator_action" label="操作内容" />
        <el-table-column prop="affected_device" label="相关设备" width="140" />
        <el-table-column prop="operator" label="操作人" width="90" />
      </el-table>
    </div>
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
