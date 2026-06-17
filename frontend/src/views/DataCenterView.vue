<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import PageHeader from '@/components/common/PageHeader.vue'
import PipelinePanel from '@/components/domain/PipelinePanel.vue'
import DataBrowsePanel from '@/components/domain/DataBrowsePanel.vue'
import DatasetSchemaPanel from '@/components/domain/DatasetSchemaPanel.vue'
import FlocImagePanel from '@/components/domain/FlocImagePanel.vue'

const route = useRoute()
const router = useRouter()

const TABS = ['pipeline', 'browse', 'schema', 'image']
const activeTab = ref(TABS.includes(String(route.query.tab)) ? String(route.query.tab) : 'pipeline')

// tab 状态同步到 URL，便于刷新/分享时停留在同一标签页
watch(activeTab, (tab) => {
  router.replace({ query: { ...route.query, tab } })
})
</script>

<template>
  <div>
    <PageHeader
      title="数据中心"
      description="数据清洗流水线、合并数据浏览与数据表定义。表格与矾花图像两条数据线均已打通（清洗对齐、特征提取、训练数据集导出）。"
    />

    <el-tabs v-model="activeTab" class="center-tabs">
      <el-tab-pane label="数据处理" name="pipeline">
        <PipelinePanel v-if="activeTab === 'pipeline'" />
      </el-tab-pane>
      <el-tab-pane label="数据浏览" name="browse">
        <DataBrowsePanel v-if="activeTab === 'browse'" />
      </el-tab-pane>
      <el-tab-pane label="字段与数据集" name="schema">
        <DatasetSchemaPanel v-if="activeTab === 'schema'" />
      </el-tab-pane>
      <el-tab-pane label="图像数据处理" name="image">
        <FlocImagePanel v-if="activeTab === 'image'" />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<style scoped>
.center-tabs :deep(.el-tabs__item) {
  font-size: 14px;
}
</style>
