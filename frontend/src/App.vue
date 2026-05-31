<template>
  <div id="app-layout">
    <nav class="top-nav">
      <div class="nav-brand">🧠 AI头脑风暴</div>
      <div class="nav-links">
        <router-link to="/" class="nav-link">头脑风暴</router-link>
        <router-link to="/graph" class="nav-link">知识图谱详情</router-link>
        <router-link to="/agents" class="nav-link">Agent配置</router-link>
        <router-link to="/debug" class="nav-link">
          调试
          <span v-if="debugStore.waitingStep" class="nav-dot"></span>
          <span v-else-if="debugStore.llmCalls.length" class="nav-badge">{{ debugStore.llmCalls.length }}</span>
        </router-link>
      </div>
      <div class="nav-status" :class="wsStatusClass">
        {{ wsStatusText }}
      </div>
    </nav>
    <main class="main-content">
      <router-view />
    </main>
  </div>
</template>

<script setup>
import { computed, onMounted } from 'vue'
import { useWebSocket } from './composables/useWebSocket.js'
import { useDebugStore } from './stores/debug.js'

const { status, connect } = useWebSocket()
const debugStore = useDebugStore()

const wsStatusClass = computed(() => ({
  'status-connected': status.value === 'connected',
  'status-disconnected': status.value !== 'connected'
}))

const wsStatusText = computed(() => ({
  connected: '● 已连接',
  disconnected: '● 未连接',
  connecting: '● 连接中...'
}[status.value] || '● 未连接'))

onMounted(() => connect())
</script>

<style scoped>
#app-layout {
  height: 100vh;
  display: flex;
  flex-direction: column;
}

.top-nav {
  display: flex;
  align-items: center;
  padding: 0 20px;
  height: 52px;
  background: #f0f2f5;
  border-bottom: 1px solid #e2e6ec;
  flex-shrink: 0;
  gap: 24px;
}

.nav-brand {
  font-size: 18px;
  font-weight: 700;
  color: #4f9cf9;
  letter-spacing: 0.5px;
}

.nav-links {
  display: flex;
  gap: 8px;
}

.nav-link {
  padding: 6px 14px;
  border-radius: 6px;
  text-decoration: none;
  color: #5a6577;
  font-size: 14px;
  transition: all 0.2s;
}
.nav-link:hover,
.nav-link.router-link-active {
  background: #e5e7eb;
  color: #111827;
}

.nav-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #faad14;
  margin-left: 6px;
  animation: pulse 1.2s ease-in-out infinite;
}
@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.3; }
}
.nav-badge {
  display: inline-block;
  margin-left: 6px;
  padding: 0 6px;
  min-width: 16px;
  height: 16px;
  line-height: 16px;
  font-size: 10px;
  border-radius: 8px;
  background: #e2e6ec;
  color: #5a6577;
  text-align: center;
}

.nav-status {
  margin-left: auto;
  font-size: 12px;
}
.status-connected { color: #52c41a; }
.status-disconnected { color: #ff4d4f; }

.main-content {
  flex: 1;
  overflow: hidden;
}
</style>
