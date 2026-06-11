<script setup lang="ts">
/** 工艺滞后关系示意：投药 t → 矾花图像 t+24min → 出水浊度 t+48min */
const stages = [
  { time: 't', label: '投药与原水工况', sub: '加药点', color: '#facc15' },
  { time: 't + 24 min', label: '矾花图像采集', sub: '絮凝池末端', color: '#22d3ee' },
  { time: 't + 48 min', label: '出水浊度对应值', sub: '沉淀池出水', color: '#4ade80' }
]
</script>

<template>
  <div class="lag-flow">
    <template v-for="(stage, index) in stages" :key="stage.time">
      <div class="lag-node">
        <div class="lag-pulse" :style="{ '--node-color': stage.color }">
          <span class="lag-time">{{ stage.time }}</span>
        </div>
        <div class="lag-label">{{ stage.label }}</div>
        <div class="lag-sub">{{ stage.sub }}</div>
      </div>
      <div v-if="index < stages.length - 1" class="lag-arrow">
        <span class="lag-arrow-line" />
        <span class="lag-arrow-head">▶</span>
      </div>
    </template>
  </div>
</template>

<style scoped>
.lag-flow {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 8px 0;
}

.lag-node {
  text-align: center;
  min-width: 130px;
}

.lag-pulse {
  position: relative;
  display: inline-grid;
  place-items: center;
  padding: 10px 18px;
  border-radius: 999px;
  border: 1px solid var(--node-color);
  background: color-mix(in srgb, var(--node-color) 12%, transparent);
  box-shadow: 0 0 14px color-mix(in srgb, var(--node-color) 40%, transparent);
  animation: pulse 2.6s ease-in-out infinite;
}

.lag-time {
  font-family: 'DIN Alternate', 'Bahnschrift', monospace;
  font-weight: 700;
  font-size: 15px;
  color: var(--node-color);
}

.lag-label {
  margin-top: 8px;
  font-size: 13px;
  color: var(--wq-text-primary);
}

.lag-sub {
  font-size: 11px;
  color: var(--wq-text-secondary);
}

.lag-arrow {
  display: flex;
  align-items: center;
  color: var(--wq-cyan);
  margin-bottom: 34px;
}

.lag-arrow-line {
  width: 46px;
  height: 1px;
  background: linear-gradient(90deg, transparent, var(--wq-cyan));
}

.lag-arrow-head {
  font-size: 10px;
}

@keyframes pulse {
  0%, 100% { box-shadow: 0 0 10px color-mix(in srgb, var(--node-color) 30%, transparent); }
  50% { box-shadow: 0 0 22px color-mix(in srgb, var(--node-color) 65%, transparent); }
}
</style>
