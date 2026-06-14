<script setup lang="ts">
/** ECharts 通用封装：传入 option，自动响应容器尺寸变化与 option 更新。
 *  用 ResizeObserver 监听容器实际尺寸，解决在抽屉/标签页中初始化时
 *  容器宽度为 0 导致图表缩成一条的问题。 */
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import type { EChartsOption } from 'echarts'

const props = defineProps<{ option: EChartsOption; height?: string }>()

const chartRef = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null
let observer: ResizeObserver | null = null

function render() {
  if (!chart && chartRef.value) {
    chart = echarts.init(chartRef.value)
  }
  chart?.setOption(props.option, true)
}

onMounted(() => {
  render()
  // 容器尺寸变化（含抽屉展开动画结束、窗口缩放）时重新适配
  observer = new ResizeObserver(() => {
    if (chartRef.value && chartRef.value.clientWidth > 0) {
      chart?.resize()
    }
  })
  if (chartRef.value) observer.observe(chartRef.value)
})

watch(() => props.option, render, { deep: true })

onBeforeUnmount(() => {
  observer?.disconnect()
  observer = null
  chart?.dispose()
  chart = null
})
</script>

<template>
  <div ref="chartRef" class="base-chart" :style="{ height: height ?? '320px' }" />
</template>

<style scoped>
.base-chart {
  width: 100%;
}
</style>
