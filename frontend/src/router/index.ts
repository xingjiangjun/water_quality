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
          path: 'prediction/multimodal',
          name: 'multimodal-prediction',
          component: () => import('@/views/MultimodalPredictionView.vue'),
          meta: { title: '多模态预测' }
        },
        {
          path: 'data',
          name: 'data-center',
          component: () => import('@/views/DataCenterView.vue'),
          meta: { title: '数据中心' }
        },
        // 旧路由重定向，保持外部链接兼容
        { path: 'data/management', redirect: { path: '/data', query: { tab: 'browse' } } },
        { path: 'data/schema', redirect: { path: '/data', query: { tab: 'schema' } } },
        {
          path: 'model',
          name: 'model-center',
          component: () => import('@/views/ModelCenterView.vue'),
          meta: { title: '模型中心' }
        },
        { path: 'model/status', redirect: { path: '/model', query: { tab: 'status' } } },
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
