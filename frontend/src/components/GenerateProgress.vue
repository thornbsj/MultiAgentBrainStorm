<template>
  <p class="gen-hint">
    正在为 <b>{{ confirmedTotal }}</b> 个角色生成 Skill 文件（旧 config 已自动备份）。
  </p>
  <div class="gen-progress-wrap">
    <div class="gen-progress-bar">
      <div class="gen-progress-fill" :style="{ width: progressPercent + '%' }"></div>
    </div>
    <div class="gen-progress-text">
      {{ completedCount }} / {{ confirmedTotal }} 完成
      <span v-if="failedCount > 0" class="gen-progress-failed">· {{ failedCount }} 失败</span>
    </div>
  </div>

  <div class="gen-agents-list">
    <div
      v-for="item in progressList"
      :key="item.phase + '-' + item.name"
      class="gen-agent-row"
    >
      <span class="gen-agent-phase-badge" :class="'phase-' + item.phase">
        {{ item.phase === 'div' ? '发散' : '标准' }}
      </span>
      <span class="gen-agent-name">{{ item.name }}</span>
      <span class="gen-agent-status" :class="'status-' + item.status">
        <span v-if="item.status === 'pending'" class="status-dot pending"></span>
        <span v-else-if="item.status === 'generating'" class="status-dot generating"></span>
        <span v-else-if="item.status === 'done'" class="status-dot done">✓</span>
        <span v-else-if="item.status === 'error'" class="status-dot error" :title="item.error">✗</span>
        <span class="status-label">{{ statusLabel(item.status) }}</span>
      </span>
    </div>
  </div>

  <div v-if="errorMsg" class="gen-error">{{ errorMsg }}</div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  progressList: { type: Array, required: true },
  confirmedTotal: { type: Number, required: true },
  errorMsg: { type: String, default: '' }
})

const completedCount = computed(() => props.progressList.filter(p => p.status === 'done').length)
const failedCount = computed(() => props.progressList.filter(p => p.status === 'error').length)
const progressPercent = computed(() => {
  if (!props.confirmedTotal) return 0
  return Math.round(((completedCount.value + failedCount.value) / props.confirmedTotal) * 100)
})

function statusLabel(s) {
  return {
    pending: '等待中',
    generating: '生成中...',
    done: '完成',
    error: '失败'
  }[s] || s
}
</script>

<style scoped>
.gen-hint {
  margin: 0 0 12px 0;
  font-size: 13px;
  color: #5a6577;
  line-height: 1.5;
}

.gen-progress-wrap { margin-bottom: 16px; }
.gen-progress-bar {
  width: 100%;
  height: 8px;
  background: #e5e7eb;
  border-radius: 4px;
  overflow: hidden;
}
.gen-progress-fill {
  height: 100%;
  background: linear-gradient(90deg, #4f9cf9, #60a5fa);
  transition: width 0.4s ease;
}
.gen-progress-text {
  font-size: 12px;
  color: #5a6577;
  margin-top: 6px;
}
.gen-progress-failed { color: #dc2626; }

.gen-agents-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 300px;
  overflow-y: auto;
}

.gen-agent-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  background: #f9fafb;
  border: 1px solid #e2e6ec;
  border-radius: 6px;
  font-size: 13px;
}

.gen-agent-phase-badge {
  font-size: 10px;
  font-weight: 500;
  padding: 2px 6px;
  border-radius: 3px;
}
.phase-div { background: #fef9c3; color: #a16207; }
.phase-conv { background: #d1fae5; color: #15803d; }

.gen-agent-name {
  flex: 1;
  color: #1a202c;
  font-weight: 500;
}

.gen-agent-status {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
}

.status-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
.status-dot.pending { background: #d1d5db; }
.status-dot.generating {
  background: #4f9cf9;
  animation: pulse 1s infinite;
}
.status-dot.done {
  background: #10b981;
  width: auto;
  height: auto;
  border-radius: 0;
  font-size: 12px;
  color: #10b981;
}
.status-dot.error {
  background: #dc2626;
  width: auto;
  height: auto;
  border-radius: 0;
  font-size: 12px;
  color: #dc2626;
}

.status-label { color: #5a6577; }
.status-done .status-label { color: #10b981; }
.status-error .status-label { color: #dc2626; }

@keyframes pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.5; transform: scale(1.2); }
}

.gen-error {
  margin-top: 12px;
  padding: 10px 14px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 6px;
  color: #b91c1c;
  font-size: 12px;
}
</style>
