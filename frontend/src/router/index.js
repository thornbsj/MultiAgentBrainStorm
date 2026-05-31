import { createRouter, createWebHistory } from 'vue-router'
import HomeView from '../views/HomeView.vue'
import AgentConfigView from '../views/AgentConfigView.vue'
import DebugView from '../views/DebugView.vue'
import GraphDetailView from '../views/GraphDetailView.vue'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', name: 'home', component: HomeView },
    { path: '/agents', name: 'agents', component: AgentConfigView },
    { path: '/debug', name: 'debug', component: DebugView },
    { path: '/graph', name: 'graph', component: GraphDetailView }
  ]
})

export default router
