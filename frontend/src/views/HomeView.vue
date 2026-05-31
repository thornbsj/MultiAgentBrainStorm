<template>
  <div class="home-layout">
    <div class="left-panel">
      <AgentList />
    </div>
    <div class="center-panel">
      <div class="center-header">
        <span class="stream-title">中心视图</span>
        <div class="focus-toggle">
          <button
            class="toggle-btn"
            :class="{ active: focusMode === 'graph' }"
            @click="focusMode = 'graph'"
          >知识图谱</button>
          <button
            class="toggle-btn"
            :class="{ active: focusMode === 'chat' }"
            @click="focusMode = 'chat'"
          >对话</button>
        </div>
      </div>
      <div class="center-content">
        <GraphPanel v-show="focusMode === 'graph'" :drill-down="false" />
        <BubbleStream v-show="focusMode === 'chat'" />
      </div>
    </div>
    <div class="right-panel">
      <!-- 右侧面板显示非焦点视图 -->
      <GraphPanel v-show="focusMode === 'chat'" :drill-down="false" />
      <BubbleStream v-show="focusMode === 'graph'" />
    </div>
    <div class="bottom-panel">
      <ControlPanel />
    </div>
    <TopicReviewDialog
      :visible="sessionStore.showTopicReview"
      :topics="sessionStore.reviewTopics"
      @confirmed="sessionStore.showTopicReview = false"
    />
  </div>
</template>

<script setup>
import AgentList from '../components/AgentList.vue'
import BubbleStream from '../components/BubbleStream.vue'
import GraphPanel from '../components/GraphPanel.vue'
import ControlPanel from '../components/ControlPanel.vue'
import TopicReviewDialog from '../components/TopicReviewDialog.vue'
import { ref, onMounted } from 'vue'
import { useAgentsStore } from '../stores/agents.js'
import { useSessionStore } from '../stores/session.js'

const agentsStore = useAgentsStore()
const sessionStore = useSessionStore()
const focusMode = ref('graph') // 'graph' | 'chat'
onMounted(() => agentsStore.fetchAgents())
</script>

<style scoped>
.home-layout {
  display: grid;
  grid-template-columns: 220px 1fr 320px;
  grid-template-rows: 1fr auto;
  height: 100%;
  gap: 1px;
  background: #e2e6ec;
  overflow: hidden;
}

.left-panel {
  grid-row: 1;
  grid-column: 1;
  background: #f7f8fa;
  overflow-y: auto;
}

.center-panel {
  grid-row: 1;
  grid-column: 2;
  background: #ffffff;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.center-header {
  display: flex;
  align-items: center;
  padding: 10px 16px;
  border-bottom: 1px solid #e2e6ec;
  flex-shrink: 0;
  gap: 12px;
}

.focus-toggle {
  display: flex;
  gap: 4px;
  background: #edf0f4;
  border-radius: 6px;
  padding: 2px;
  margin-left: auto;
}

.toggle-btn {
  padding: 4px 14px;
  border: none;
  border-radius: 4px;
  background: transparent;
  color: #8896ab;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;
}
.toggle-btn:hover {
  color: #4a5568;
}
.toggle-btn.active {
  background: #dde1e8;
  color: #1a202c;
  box-shadow: 0 1px 3px rgba(0,0,0,0.08);
}

.center-content {
  flex: 1;
  overflow: hidden;
}

.right-panel {
  grid-row: 1;
  grid-column: 3;
  background: #f7f8fa;
  overflow: hidden;
}

.bottom-panel {
  grid-row: 2;
  grid-column: 1 / -1;
  background: #f0f2f5;
  border-top: 1px solid #e2e6ec;
  overflow: auto;
}
</style>
