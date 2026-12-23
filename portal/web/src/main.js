import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import Approvals from './Approvals.vue'
import Audit from './Audit.vue'
import App from './App.vue'
import Home from './Home.vue'
import Flow from './Flow.vue'
import Measurements from './Measurements.vue'
import Record from './Record.vue'
import Reviews from './Reviews.vue'
import Agent from './Agent.vue'
import Processes from './Processes.vue'
import './style.css'

// Keep filters, document numbers and deep links from shared reports.
const quality = (path, component, tab) => [
  {path:'/quality'+path, component, meta:{quality:tab}},
  {path, redirect:to=>({path:'/quality'+to.path,query:to.query,hash:to.hash})}
]
const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/audit', component: Audit },
    { path: '/changes', component: Approvals },
    { path:'/quality',redirect:'/quality/measurements' },
    ...quality('/processes', Processes, 'processes'),
    { path:'/space',redirect:to=>({path:'/flow',query:{...to.query,view:'3d'},hash:to.hash}) },
    { path: '/', redirect: '/home' }, { path: '/home', component: Home },
    { path: '/flow', component: Flow }, { path: '/agent', component: Agent },
    ...quality('/measurements', Measurements, 'measurements'),
    ...quality('/measurements/:id(\\d+)', Record, 'measurements'),
    ...quality('/reviews/:id(\\d+)?', Reviews, 'reviews'),
    { path: '/:fallback(.*)', redirect: '/home' }
  ],
  scrollBehavior: () => ({ top: 0 })
})
createApp(App).use(router).mount('#app')
