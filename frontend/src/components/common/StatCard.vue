<script setup lang="ts">
defineProps<{
  label: string
  value: string | number
  unit?: string
  hint?: string
  accent?: string
}>()
</script>

<template>
  <div class="stat-card glass-card" :style="{ '--accent': accent ?? 'var(--wq-cyan)' }">
    <div class="stat-label">{{ label }}</div>
    <div class="stat-value-row">
      <span class="stat-value metric-value">{{ value }}</span>
      <span v-if="unit" class="stat-unit">{{ unit }}</span>
    </div>
    <div v-if="hint" class="stat-hint">{{ hint }}</div>
    <div class="stat-glow" />
  </div>
</template>

<style scoped>
.stat-card {
  position: relative;
  padding: 16px 18px;
  overflow: hidden;
}

.stat-label {
  font-size: 13px;
  color: var(--wq-text-secondary);
}

.stat-value-row {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-top: 6px;
}

.stat-value {
  font-size: 30px;
  line-height: 1.1;
}

.stat-unit {
  font-size: 12px;
  color: var(--wq-text-secondary);
}

.stat-hint {
  margin-top: 6px;
  font-size: 11px;
  color: var(--wq-text-secondary);
}

.stat-glow {
  position: absolute;
  right: -22px;
  top: -22px;
  width: 84px;
  height: 84px;
  border-radius: 50%;
  background: radial-gradient(circle, color-mix(in srgb, var(--accent) 28%, transparent), transparent 70%);
  pointer-events: none;
}
</style>
