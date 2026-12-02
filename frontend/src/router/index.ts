import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import TransportDispatch from '@/views/TransportDispatch.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 婚车批次换乘是专用工作台，必须排在动态模块路由之前以免被 :moduleKey 抢占。
    { path: '/transport-dispatch', name: 'transport-dispatch', component: TransportDispatch },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
