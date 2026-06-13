<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import PageHeader from '@/components/common/PageHeader.vue'
import TrainingPanel from '@/components/domain/TrainingPanel.vue'
import ModelStatusPanel from '@/components/domain/ModelStatusPanel.vue'

const route = useRoute()
const router = useRouter()

const TABS = ['training', 'status']
const activeTab = ref(TABS.includes(String(route.query.tab)) ? String(route.query.tab) : 'training')

watch(activeTab, (tab) => {
  router.replace({ query: { ...route.query, tab } })
})
</script>

<template>
  <div>
    <PageHeader
      title="模型中心"
      description="用不同数据与框架训练模型、横向对比指标，并将选中的模型激活到出水浊度预测与加药推荐。"
    />

    <el-tabs v-model="activeTab" class="center-tabs">
      <el-tab-pane label="模型训练" name="training">
        <TrainingPanel v-if="activeTab === 'training'" />
      </el-tab-pane>
      <el-tab-pane label="模型状态" name="status">
        <ModelStatusPanel v-if="activeTab === 'status'" />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<style scoped>
.center-tabs :deep(.el-tabs__item) {
  font-size: 14px;
}
</style>
