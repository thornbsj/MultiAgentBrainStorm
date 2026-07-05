<template>
  <div class="agent-list">
    <div class="panel-title">参与者</div>

    <!-- 发散轮参与者 -->
    <div class="group-section">
      <div class="group-header">
        <span class="group-dot group-dot-div"></span>
        <span class="group-label">发散轮</span>
        <span class="group-count">{{ agentsStore.agentsDiv.length }}</span>
      </div>
      <div v-for="agent in agentsStore.agentsDiv" :key="'div-' + agent.id" class="agent-item">
        <div class="agent-avatar-wrap">
          <img
            v-if="agent.avatar_url && !failedAvatars.has(agent.id)"
            :src="avatarUrl(agent.avatar_url)"
            class="agent-avatar"
            @error="failedAvatars.add(agent.id)"
            :alt="agent.name"
          />
          <div v-else class="agent-avatar-default">
            {{ agent.name.charAt(0) }}
          </div>
          <span class="status-dot" :class="agent.status || 'idle'"></span>
        </div>
        <div class="agent-info">
          <div class="agent-name-row">
            <span class="agent-name">{{ agent.name }}</span>
          </div>
          <div class="agent-personality">{{ agent.personality }}</div>
          <div class="agent-status-text">{{ statusText(agent.status) }}</div>
        </div>
      </div>
      <div v-if="agentsStore.agentsDiv.length === 0" class="empty-group">暂无发散轮 Agent</div>
    </div>

    <!-- 标准轮参与者 -->
    <div class="group-section">
      <div class="group-header">
        <span class="group-dot group-dot-conv"></span>
        <span class="group-label">标准轮</span>
        <span class="group-count">{{ agentsStore.agentsConv.length }}</span>
      </div>
      <div v-for="agent in agentsStore.agentsConv" :key="'conv-' + agent.id" class="agent-item">
        <div class="agent-avatar-wrap">
          <img
            v-if="agent.avatar_url && !failedAvatars.has(agent.id)"
            :src="avatarUrl(agent.avatar_url)"
            class="agent-avatar"
            @error="failedAvatars.add(agent.id)"
            :alt="agent.name"
          />
          <div v-else class="agent-avatar-default">
            {{ agent.name.charAt(0) }}
          </div>
          <span class="status-dot" :class="agent.status || 'idle'"></span>
        </div>
        <div class="agent-info">
          <div class="agent-name-row">
            <span class="agent-name">{{ agent.name }}</span>
            <button
              class="btn-dim-tag"
              :class="{ 'has-dims': agent.eval_dimension_keys && agent.eval_dimension_keys.length > 0 }"
              :disabled="isRunning || isPaused"
              @click.stop="openDimDialog(agent)"
              :title="agent.eval_dimension_keys && agent.eval_dimension_keys.length > 0 ? `已分配 ${agent.eval_dimension_keys.length} 个维度` : '点击配置评分维度'"
            >维度</button>
          </div>
          <div class="agent-personality">{{ agent.personality }}</div>
          <div class="agent-status-text">{{ statusText(agent.status) }}</div>
        </div>
      </div>
      <div v-if="agentsStore.agentsConv.length === 0" class="empty-group">暂无标准轮 Agent</div>
    </div>

    <div v-if="agentsStore.agentsDiv.length === 0 && agentsStore.agentsConv.length === 0" class="empty-tip">
      暂无Agent，请前往<br><router-link to="/agents">Agent配置</router-link>添加
    </div>

    <!-- 评分维度分配弹窗 -->
    <AgentDimensionDialog
      :visible="showDimDialog"
      :agent="dimDialogAgent"
      :all-dimensions="allDimensions"
      phase="conv"
      @close="showDimDialog = false"
      @saved="handleDimSaved"
    />
  </div>
</template>

<script setup>
import { useAgentsStore } from '../stores/agents.js'
import { useSessionStore } from '../stores/session.js'
import { useAvatarCache } from '../composables/useAvatarCache.js'
import { dimensionApi } from '../api/index.js'
import AgentDimensionDialog from './AgentDimensionDialog.vue'
import { computed, ref, reactive, onMounted } from 'vue'
import { createLogger } from '../utils/logger.js'

const logger = createLogger('AgentList')

const agentsStore = useAgentsStore()
const sessionStore = useSessionStore()
const { avatarUrl } = useAvatarCache()

const failedAvatars = reactive(new Set())

const isRunning = computed(() => sessionStore.status === 'running')
const isPaused = computed(() => sessionStore.status === 'paused')

// 评分维度弹窗状态
const showDimDialog = ref(false)
const dimDialogAgent = ref(null)
const allDimensions = ref([])

onMounted(async () => {
  await loadDimensions()
})

async function loadDimensions() {
  try {
    const resp = await dimensionApi.get()
    allDimensions.value = (resp.data.dimensions || []).map(d => ({ ...d }))
  } catch (e) {
    logger.error('加载评分维度失败:', e)
  }
}

function openDimDialog(agent) {
  dimDialogAgent.value = agent
  showDimDialog.value = true
}

function handleDimSaved() {
  // store 已更新，无需额外操作
}

function statusText(status) {
  return { idle: '', speaking: '💬 发言中', thinking: '🧠 思考中', voting: '🗳️ 投票中' }[status] || ''
}
</script>

<style scoped>
.agent-list {
  padding: 12px 0;
}
.panel-title {
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 1px;
  color: #8896ab;
  padding: 0 16px 8px;
  border-bottom: 1px solid #e2e6ec;
  margin-bottom: 8px;
}

.group-section {
  margin-bottom: 8px;
}
.group-header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 16px;
  background: #ffffff;
  border-top: 1px solid #e2e6ec;
  border-bottom: 1px solid #e2e6ec;
}
.group-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}
.group-dot-div { background: #fadb14; }
.group-dot-conv { background: #52c41a; }
.group-label {
  font-size: 12px;
  font-weight: 600;
  color: #1a202c;
}
.group-count {
  margin-left: auto;
  font-size: 11px;
  color: #8896ab;
  font-family: monospace;
}
.empty-group {
  font-size: 12px;
  color: #c9cdd6;
  padding: 8px 16px;
  font-style: italic;
}
.agent-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 16px;
  cursor: default;
  transition: background 0.15s;
}
.agent-item:hover {
  background: #edf0f4;
}
.agent-avatar-wrap {
  position: relative;
  width: 38px;
  height: 38px;
  flex-shrink: 0;
}
.agent-avatar {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  object-fit: cover;
}
.agent-avatar-default {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  background: linear-gradient(135deg, #4f9cf9, #6c5ce7);
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 16px;
  color: white;
}
.status-dot {
  position: absolute;
  bottom: 1px;
  right: 1px;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  border: 2px solid #f7f8fa;
}
.status-dot.idle { background: #52c41a; }
.status-dot.speaking { background: #4f9cf9; animation: pulse 1s infinite; }
.status-dot.thinking { background: #9b59b6; animation: pulse 1s infinite; }
.status-dot.voting { background: #fa8c16; animation: pulse 1s infinite; }

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.4; }
}

.agent-info { overflow: hidden; flex: 1; }
.agent-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 2px;
}
.agent-name { 
  font-size: 14px; 
  font-weight: 600; 
  color: #1a202c; 
  white-space: nowrap; 
  overflow: hidden; 
  text-overflow: ellipsis;
  flex: 1;
}
.btn-dim-tag {
  background: transparent;
  border: 1px solid #e2e6ec;
  border-radius: 3px;
  color: #8896ab;
  font-size: 10px;
  padding: 1px 6px;
  cursor: pointer;
  transition: all 0.15s;
  white-space: nowrap;
  flex-shrink: 0;
}
.btn-dim-tag:hover:not(:disabled) {
  border-color: #4f9cf9;
  color: #4f9cf9;
}
.btn-dim-tag.has-dims {
  border-color: #93c5fd;
  color: #4f9cf9;
  background: #e8f0fe;
}
.btn-dim-tag:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
.agent-personality { font-size: 11px; color: #8896ab; }
.agent-status-text { font-size: 11px; color: #4f9cf9; min-height: 16px; }

.empty-tip {
  text-align: center;
  color: #8896ab;
  font-size: 13px;
  padding: 24px 16px;
  line-height: 1.8;
}
.empty-tip a { color: #4f9cf9; }
</style>
