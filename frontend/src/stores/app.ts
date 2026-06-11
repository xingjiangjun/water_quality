import { defineStore } from 'pinia'

/** 系统级常量与设置（当前阶段只读） */
export const useAppStore = defineStore('app', {
  state: () => ({
    appTitle: '水质混凝投药与矾花图像预测平台',
    disclaimer: '本系统当前为算法原型，仅用于辅助决策，不直接控制投药设备。',
    settings: {
      floc_lag_minutes: 24,
      effluent_lag_minutes: 48,
      default_image_sampling_minutes: 5,
      abnormal_image_sampling_minutes: 1,
      default_safety_margin: 0.05,
      pac_concentration_kg_per_l: 0.294,
      api_base_url: (import.meta.env.VITE_API_BASE_URL as string | undefined) || '同源代理 /api'
    }
  })
})
