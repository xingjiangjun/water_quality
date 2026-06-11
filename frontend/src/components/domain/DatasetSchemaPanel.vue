<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { fetchDatasetSchema } from '@/api/datasets'
import type { TableSchema } from '@/types/dataset'

const tables = ref<TableSchema[]>([])
const activeTab = ref('sensor_raw')
const loading = ref(true)

onMounted(async () => {
  try {
    const data = await fetchDatasetSchema()
    tables.value = data.tables
    if (tables.value.length > 0) activeTab.value = tables.value[0].table_name
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div>
    <div class="glass-card is-static schema-card" v-loading="loading">
      <el-tabs v-model="activeTab">
        <el-tab-pane
          v-for="table in tables"
          :key="table.table_name"
          :label="table.table_name"
          :name="table.table_name"
        >
          <div class="table-head">
            <span class="table-title">{{ table.title }}</span>
            <el-tag size="small" effect="dark" :type="table.status === 'real' ? 'success' : 'info'">
              {{ table.status === 'real' ? '已有真实数据' : '规划中' }}
            </el-tag>
            <el-tag size="small" effect="plain" type="info">{{ table.fields.length }} 个字段</el-tag>
          </div>
          <p class="table-purpose">{{ table.purpose }}</p>
          <el-table :data="table.fields" size="small" stripe>
            <el-table-column prop="name" label="字段名" width="280">
              <template #default="{ row }">
                <code class="field-name">{{ row.name }}</code>
              </template>
            </el-table-column>
            <el-table-column prop="type" label="类型" width="110" />
            <el-table-column prop="unit" label="单位" width="110">
              <template #default="{ row }">{{ row.unit ?? '—' }}</template>
            </el-table-column>
            <el-table-column prop="description" label="说明" />
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </div>
  </div>
</template>

<style scoped>
.schema-card {
  padding: 18px 22px;
  min-height: 420px;
}

.table-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 4px;
}

.table-title {
  font-size: 15px;
  font-weight: 700;
}

.table-purpose {
  font-size: 13px;
  color: var(--wq-text-secondary);
  margin: 4px 0 14px;
}

.field-name {
  color: var(--wq-cyan);
  font-size: 12px;
}
</style>
