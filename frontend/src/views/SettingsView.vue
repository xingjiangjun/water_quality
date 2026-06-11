<script setup lang="ts">
import PageHeader from '@/components/common/PageHeader.vue'
import LagFlowDiagram from '@/components/common/LagFlowDiagram.vue'
import { useAppStore } from '@/stores/app'

const appStore = useAppStore()
const s = appStore.settings

const settingRows = [
  { key: 'floc_lag_minutes', label: '矾花图像滞后（分钟）', value: s.floc_lag_minutes, desc: '投药时刻 t 到矾花图像采集的工艺滞后' },
  { key: 'effluent_lag_minutes', label: '出水浊度滞后（分钟）', value: s.effluent_lag_minutes, desc: '投药时刻 t 到出水浊度响应的工艺滞后' },
  { key: 'default_image_sampling_minutes', label: '常规图像采样间隔（分钟）', value: s.default_image_sampling_minutes, desc: '正常工况下矾花相机采集间隔' },
  { key: 'abnormal_image_sampling_minutes', label: '异常图像采样间隔（分钟）', value: s.abnormal_image_sampling_minutes, desc: '异常工况下加密采集间隔' },
  { key: 'default_safety_margin', label: '默认安全裕度（NTU）', value: s.default_safety_margin, desc: '指标推荐时预测值与目标值之间预留的余量' },
  { key: 'pac_concentration_kg_per_l', label: 'PAC 药液浓度（kg/L）', value: s.pac_concentration_kg_per_l, desc: '泵流量与投药指标 kg/kt 换算所用浓度，一般固定' },
  { key: 'api_base_url', label: 'API 服务地址', value: s.api_base_url, desc: '后端 FastAPI 服务地址（VITE_API_BASE_URL）' }
]
</script>

<template>
  <div>
    <PageHeader title="系统设置" description="系统级常量与配置项，当前阶段为只读展示。" />

    <div class="glass-card is-static section-card">
      <h3 class="card-title">工艺滞后关系</h3>
      <LagFlowDiagram />
    </div>

    <div class="glass-card is-static section-card">
      <h3 class="card-title">配置常量（只读）</h3>
      <el-table :data="settingRows" size="default">
        <el-table-column prop="key" label="配置项" width="300">
          <template #default="{ row }">
            <code class="setting-key">{{ row.key }}</code>
          </template>
        </el-table-column>
        <el-table-column prop="label" label="名称" width="240" />
        <el-table-column prop="value" label="当前值" width="200">
          <template #default="{ row }">
            <span class="setting-value">{{ row.value }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="desc" label="说明" />
      </el-table>
    </div>

    <el-alert
      :title="appStore.disclaimer"
      type="warning"
      :closable="false"
      show-icon
    />
  </div>
</template>

<style scoped>
.section-card {
  padding: 18px 22px;
  margin-bottom: 16px;
}

.setting-key {
  color: var(--wq-cyan);
  font-size: 12px;
}

.setting-value {
  font-weight: 700;
  color: var(--wq-text-primary);
}
</style>
