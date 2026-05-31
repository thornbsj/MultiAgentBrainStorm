<template>
  <div class="bubble-stream">
    <div class="stream-header">
      <span class="stream-title">对话流</span>
      <span class="bubble-count">{{ sessionStore.bubbles.length }} 条</span>
    </div>
    <div class="stream-body" ref="streamRef">
      <div v-if="sessionStore.bubbles.length === 0" class="empty-state">
        <div class="empty-icon">💡</div>
        <div>输入主题并点击"开始"，Agent们将在此展示讨论过程</div>
      </div>
      <TransitionGroup name="bubble-fade">
        <template v-for="bubble in sessionStore.bubbles" :key="bubble.id">
          <!-- 阶段分隔线 -->
          <div v-if="isPhaseChange(bubble)" class="phase-divider">
            <div class="divider-line"></div>
            <span class="divider-label">{{ bubble.content }}</span>
            <div class="divider-line"></div>
          </div>
          <!-- 论点标题 -->
          <div v-else-if="isTopicStart(bubble)" class="topic-header">
            <span class="topic-icon">💡</span>
            <span class="topic-text">{{ bubble.content }}</span>
          </div>
          <!-- 普通气泡 -->
          <Bubble
            v-else
            :type="bubble.type"
            :action="bubble.action"
            :agent-name="bubble.agent_name"
            :avatar="bubble.avatar"
            :content="bubble.content"
            :thinking="bubble.thinking"
            :round="bubble.round"
            :timestamp="bubble.timestamp"
            :bubble="bubble"
          />
        </template>
      </TransitionGroup>
    </div>
  </div>
</template>

<script setup>
import { ref, watch, nextTick } from 'vue'
import { useSessionStore } from '../stores/session.js'
import Bubble from './Bubble.vue'

const sessionStore = useSessionStore()
const streamRef = ref(null)

function isPhaseChange(bubble) {
  return bubble.type === 'system' &&
    (bubble.content.includes('发散轮') ||
     bubble.content.includes('标准轮') ||
     bubble.content.includes('阶段'))
}

function isTopicStart(bubble) {
  return bubble.type === 'system' && bubble.content.includes('开始讨论论点')
}

watch(
  () => sessionStore.bubbles.length,
  () => {
    nextTick(() => {
      if (streamRef.value) {
        streamRef.value.scrollTop = streamRef.value.scrollHeight
      }
    })
  }
)
</script>

<style scoped>
.bubble-stream {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.stream-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 16px;
  border-bottom: 1px solid #e2e6ec;
  flex-shrink: 0;
}
.stream-title {
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 1px;
  color: #8896ab;
}
.bubble-count {
  font-size: 11px;
  color: #9ca3af;
}

.stream-body {
  flex: 1;
  overflow-y: auto;
  padding: 12px 16px;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  gap: 16px;
  color: #9ca3af;
  font-size: 14px;
  text-align: center;
}
.empty-icon {
  font-size: 48px;
}

/* 阶段分隔线 */
.phase-divider {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 16px 0;
  padding: 0 8px;
}
.divider-line {
  flex: 1;
  height: 1px;
  background: linear-gradient(to right, transparent, #a0aec0, transparent);
}
.divider-label {
  font-size: 13px;
  color: #4a5568;
  white-space: nowrap;
  font-weight: 600;
}

/* 论点标题 */
.topic-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 12px 0 8px;
  padding: 8px 12px;
  background: rgba(66, 153, 225, 0.1);
  border-left: 3px solid #4299e1;
  border-radius: 0 6px 6px 0;
}
.topic-icon {
  font-size: 16px;
  flex-shrink: 0;
}
.topic-text {
  font-size: 14px;
  color: #1a202c;
  font-weight: 500;
}

/* 气泡动画 */
.bubble-fade-enter-active {
  transition: all 0.3s ease;
}
.bubble-fade-enter-from {
  opacity: 0;
  transform: translateY(10px);
}
</style>
