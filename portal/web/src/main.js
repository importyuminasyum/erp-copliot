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

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/audit', component: Audit },
    { path: '/changes', component: Approvals },
    { path: '/processes', component: Processes },
    { path: '/', redirect: '/home' }, { path: '/home', component: Home },
    { path: '/flow', component: Flow }, { path: '/agent', component: Agent },
    { path: '/measurements', component: Measurements }, { path: '/measurements/:id(\\d+)', component: Record },
    { path: '/reviews/:id(\\d+)?', component: Reviews }, { path: '/:fallback(.*)', redirect: '/home' }
  ],
  scrollBehavior: () => ({ top: 0 })
})
createApp(App).use(router).mount('#app')
