<script setup lang="ts">
import { computed } from 'vue'
import type { RiskLevel } from '@/types/waterQuality'

const props = defineProps<{ risk: RiskLevel }>()

const config = computed(() => {
  switch (props.risk) {
    case 'low':
      return { type: 'success' as const, label: '低风险' }
    case 'medium':
      return { type: 'warning' as const, label: '中风险' }
    case 'high':
      return { type: 'danger' as const, label: '高风险' }
    default:
      return { type: 'info' as const, label: '未知' }
  }
})
</script>

<template>
  <el-tag :type="config.type" effect="dark" round>{{ config.label }}</el-tag>
</template>
