import { createRouter, createWebHistory } from 'vue-router'

import MainLayout from '@/layouts/MainLayout.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      component: MainLayout,
      children: [
        {
          path: '',
          name: 'dashboard',
          component: () => import('@/views/DashboardView.vue'),
          meta: { title: '首页看板' }
        },
        {
          path: 'prediction/turbidity',
          name: 'turbidity-prediction',
          component: () => import('@/views/TurbidityPredictionView.vue'),
          meta: { title: '出水浊度预测' }
        },
        {
          path: 'recommendation/dosage',
          name: 'dosage-recommendation',
          component: () => import('@/views/DosageRecommendationView.vue'),
          meta: { title: '加药量推荐' }
        },
        {
          path: 'assessment/floc-image',
          name: 'floc-image-assessment',
          component: () => import('@/views/FlocImageAssessmentView.vue'),
          meta: { title: '矾花图像评估' }
        },
        {
          path: 'data/management',
          name: 'data-management',
          component: () => import('@/views/DataManagementView.vue'),
          meta: { title: '数据管理' }
        },
        {
          path: 'data/schema',
          name: 'dataset-schema',
          component: () => import('@/views/DatasetSchemaView.vue'),
          meta: { title: '字段与数据集' }
        },
        {
          path: 'model/status',
          name: 'model-status',
          component: () => import('@/views/ModelStatusView.vue'),
          meta: { title: '模型状态' }
        },
        {
          path: 'settings',
          name: 'settings',
          component: () => import('@/views/SettingsView.vue'),
          meta: { title: '系统设置' }
        }
      ]
    }
  ]
})

router.afterEach((to) => {
  const title = to.meta.title as string | undefined
  document.title = title ? `${title} · 水质混凝投药与矾花图像预测平台` : '水质混凝投药与矾花图像预测平台'
})

export default router
