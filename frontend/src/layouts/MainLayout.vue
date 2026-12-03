<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import dayjs from 'dayjs'
import {
  Odometer,
  TrendCharts,
  MagicStick,
  PictureRounded,
  Files,
  Connection,
  Cpu,
  Setting
} from '@element-plus/icons-vue'
import { useAppStore } from '@/stores/app'
import { fetchRuntimeAlarms, type RuntimeAlarm } from '@/api/runtime'

const route = useRoute()
const router = useRouter()
const appStore = useAppStore()

const now = ref(dayjs().format('YYYY-MM-DD HH:mm:ss'))
let timer = 0
const globalAlarms = ref<RuntimeAlarm[]>([])
let alarmTimer = 0

async function refreshAlarms() {
  try {
    globalAlarms.value = (await fetchRuntimeAlarms(true)).items
  } catch {
    // HTTP 拦截器负责提示，顶部报警不阻塞页面导航。
  }
}

function openAlarmCenter() {
  router.push({ path: '/settings', query: { tab: 'alarms' } })
}

onMounted(() => {
  timer = window.setInterval(() => {
    now.value = dayjs().format('YYYY-MM-DD HH:mm:ss')
  }, 1000)
  refreshAlarms()
  alarmTimer = window.setInterval(refreshAlarms, 15000)
})

onBeforeUnmount(() => {
  window.clearInterval(timer)
  window.clearInterval(alarmTimer)
})

const menuItems = [
  { index: '/', title: '首页看板', icon: Odometer },
  { index: '/prediction/turbidity', title: '出水浊度预测', icon: TrendCharts },
  { index: '/recommendation/dosage', title: '加药量推荐', icon: MagicStick },
  { index: '/assessment/floc-image', title: '矾花图像评估', icon: PictureRounded },
  { index: '/prediction/multimodal', title: '多模态预测', icon: Connection },
  { index: '/data', title: '数据中心', icon: Files },
  { index: '/model', title: '模型中心', icon: Cpu },
  { index: '/settings', title: '系统设置', icon: Setting }
]
</script>

<template>
  <el-container class="layout-root">
    <el-aside width="232px" class="layout-aside">
      <div class="logo-area">
        <div class="logo-drop">
          <svg viewBox="0 0 24 24" width="26" height="26" fill="none">
            <path
              d="M12 2.5C12 2.5 5 10.2 5 14.8a7 7 0 0 0 14 0C19 10.2 12 2.5 12 2.5Z"
              stroke="url(#g)"
              stroke-width="1.6"
              fill="rgba(34,211,238,0.15)"
            />
            <defs>
              <linearGradient id="g" x1="5" y1="2" x2="19" y2="22">
                <stop stop-color="#67e8f9" />
                <stop offset="1" stop-color="#409eff" />
              </linearGradient>
            </defs>
          </svg>
        </div>
        <div class="logo-text">
          <div class="logo-title">水质智能预测</div>
          <div class="logo-sub">Coagulation AI Platform</div>
        </div>
      </div>

      <el-menu :default-active="route.path" router class="layout-menu">
        <el-menu-item v-for="item in menuItems" :key="item.index" :index="item.index">
          <el-icon><component :is="item.icon" /></el-icon>
          <span>{{ item.title }}</span>
        </el-menu-item>
      </el-menu>

      <div class="lag-hint">
        <div class="lag-hint-title">工艺滞后关系</div>
        <div class="lag-hint-row"><span class="dot dot-a" />投药时刻 t</div>
        <div class="lag-hint-row"><span class="dot dot-b" />矾花图像 t + 24 min</div>
        <div class="lag-hint-row"><span class="dot dot-c" />出水浊度 t + 48 min</div>
      </div>
    </el-aside>

    <el-container class="layout-main">
      <el-header height="60px" class="layout-header">
        <div class="header-left">
          <h1 class="header-title">{{ appStore.appTitle }}</h1>
          <el-tag size="small" effect="dark" type="warning" class="proto-tag">算法原型 · 辅助决策</el-tag>
        </div>
        <div class="header-right">
          <span class="header-clock">{{ now }}</span>
        </div>
      </el-header>

      <button v-if="globalAlarms.length" type="button" class="global-alarm-bar" :class="globalAlarms[0].severity === 'green' ? 'alarm-green' : 'alarm-red'" @click="openAlarmCenter">
        <span class="alarm-light" />
        <span>全局报警：{{ globalAlarms[0].message }}</span>
        <span class="alarm-count">{{ globalAlarms.length }} 条未解决</span>
      </button>

      <el-main class="layout-content">
        <router-view v-slot="{ Component }">
          <transition name="fade-slide" appear>
            <component :is="Component" :key="route.path" />
          </transition>
        </router-view>
        <footer class="layout-footer">{{ appStore.disclaimer }}</footer>
      </el-main>
    </el-container>
  </el-container>
</template>

<style scoped>
.layout-root {
  position: relative;
  z-index: 1;
  height: 100%;
}

.layout-aside {
  display: flex;
  flex-direction: column;
  background: rgba(7, 17, 36, 0.82);
  border-right: 1px solid var(--wq-border);
  backdrop-filter: blur(16px);
}

.logo-area {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 18px 16px;
  border-bottom: 1px solid var(--wq-border);
}

.logo-drop {
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  border-radius: 12px;
  background: rgba(34, 211, 238, 0.08);
  border: 1px solid var(--wq-border-strong);
  box-shadow: var(--wq-glow);
}

.logo-title {
  font-size: 16px;
  font-weight: 700;
  letter-spacing: 1px;
}

.logo-sub {
  font-size: 10px;
  color: var(--wq-text-secondary);
  letter-spacing: 0.5px;
}

.layout-menu {
  flex: 1;
  border-right: none;
  background: transparent;
  padding: 8px;
}

.layout-menu :deep(.el-menu-item) {
  border-radius: 8px;
  margin-bottom: 2px;
  color: var(--wq-text-secondary);
}

.layout-menu :deep(.el-menu-item:hover) {
  background: rgba(64, 158, 255, 0.1);
  color: var(--wq-text-primary);
}

.layout-menu :deep(.el-menu-item.is-active) {
  background: linear-gradient(90deg, rgba(34, 211, 238, 0.16), rgba(64, 158, 255, 0.08));
  color: var(--wq-cyan);
  box-shadow: inset 2px 0 0 var(--wq-cyan);
}

.lag-hint {
  margin: 12px;
  padding: 12px 14px;
  border-radius: 10px;
  border: 1px dashed var(--wq-border-strong);
  background: rgba(13, 30, 58, 0.5);
  font-size: 12px;
  color: var(--wq-text-secondary);
}

.lag-hint-title {
  font-weight: 600;
  color: var(--wq-cyan);
  margin-bottom: 8px;
}

.lag-hint-row {
  display: flex;
  align-items: center;
  gap: 6px;
  line-height: 22px;
}

.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}
.dot-a { background: #facc15; box-shadow: 0 0 6px #facc15; }
.dot-b { background: #22d3ee; box-shadow: 0 0 6px #22d3ee; }
.dot-c { background: #4ade80; box-shadow: 0 0 6px #4ade80; }

.layout-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid var(--wq-border);
  background: rgba(7, 17, 36, 0.6);
  backdrop-filter: blur(16px);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.header-title {
  font-size: 17px;
  margin: 0;
  background: linear-gradient(90deg, #e6f1ff, #7dd3fc);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
}

.header-clock {
  font-family: 'DIN Alternate', 'Bahnschrift', monospace;
  font-size: 14px;
  color: var(--wq-cyan);
  letter-spacing: 1px;
}

.layout-content {
  padding: 20px 24px;
  overflow-y: auto;
}

.global-alarm-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 34px;
  padding: 0 18px;
  border: 0;
  color: #fff;
  font: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  animation: alarm-flash 1.4s ease-in-out infinite;
}
.global-alarm-bar:hover { filter: brightness(1.12); }
.alarm-red { background: rgba(220, 38, 38, 0.9); }
.alarm-green { background: rgba(22, 163, 74, 0.9); }
.alarm-light { width: 9px; height: 9px; border-radius: 50%; background: #fff; box-shadow: 0 0 10px #fff; }
.alarm-count { margin-left: auto; opacity: .85; }
@keyframes alarm-flash { 50% { filter: brightness(1.28); } }

.layout-footer {
  margin-top: 28px;
  padding: 14px 0 6px;
  text-align: center;
  font-size: 12px;
  color: var(--wq-text-secondary);
  border-top: 1px dashed var(--wq-border);
}
</style>
