import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import CrossLinks from '@/views/CrossLinks.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import DeviceDetailView from '@/views/DeviceDetailView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/cross-links', name: 'crossLinks', component: CrossLinks },
    // 追踪设备专属详情页（部署履历/接机核验/实地交接），须在 /:moduleKey 之前注册。
    {
      path: '/tracking_device/:deviceId',
      name: 'device-detail',
      component: DeviceDetailView,
    },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
