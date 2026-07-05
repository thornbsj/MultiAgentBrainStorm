<template>
  <div class="agent-config-view">
    <div class="page-header">
      <h2>Agent 列表</h2>
      <span class="hint">Agent 配置由后端目录 config/agents_div/ 与 config/agents_conv/ 分别管理</span>
    </div>

    <!-- 发散轮 Agent -->
    <div class="phase-section">
      <div class="phase-header phase-header-div">
        <span class="phase-dot phase-dot-div"></span>
        <h3>发散轮 Agent</h3>
        <span class="phase-count">{{ agentsStore.agentsDiv.length }} 个</span>
        <span class="phase-desc">用于发散阶段的多角度论点生成</span>
      </div>
      <div class="agents-grid">
        <div
          v-for="agent in agentsStore.agentsDiv"
          :key="'div-' + agent.id"
          class="agent-card"
          :class="{ selected: isSelected('div', agent.id) }"
          @click="selectAgent('div', agent)"
        >
          <div class="card-avatar">
            <img v-if="agent.avatar_url" :src="avatarUrl(agent.avatar_url)" :alt="agent.name" @error="onAvatarError" />
            <div v-else class="avatar-default">{{ agent.name.charAt(0) }}</div>
          </div>
          <div class="card-info">
            <div class="card-name">{{ agent.name }}</div>
            <div class="card-personality">{{ agent.personality }}</div>
            <div class="card-params">temp={{ agent.llm_params?.temperature }}</div>
          </div>
        </div>
        <div v-if="agentsStore.agentsDiv.length === 0" class="empty-phase">暂无发散轮 Agent</div>
      </div>
    </div>

    <!-- 标准轮 Agent -->
    <div class="phase-section">
      <div class="phase-header phase-header-conv">
        <span class="phase-dot phase-dot-conv"></span>
        <h3>标准轮 Agent</h3>
        <span class="phase-count">{{ agentsStore.agentsConv.length }} 个</span>
        <span class="phase-desc">用于收敛阶段的讨论与投票</span>
      </div>
      <div class="agents-grid">
        <div
          v-for="agent in agentsStore.agentsConv"
          :key="'conv-' + agent.id"
          class="agent-card"
          :class="{ selected: isSelected('conv', agent.id) }"
          @click="selectAgent('conv', agent)"
        >
          <div class="card-avatar">
            <img v-if="agent.avatar_url" :src="avatarUrl(agent.avatar_url)" :alt="agent.name" @error="onAvatarError" />
            <div v-else class="avatar-default">{{ agent.name.charAt(0) }}</div>
          </div>
          <div class="card-info">
            <div class="card-name">{{ agent.name }}</div>
            <div class="card-personality">{{ agent.personality }}</div>
            <div class="card-params">temp={{ agent.llm_params?.temperature }}</div>
          </div>
        </div>
        <div v-if="agentsStore.agentsConv.length === 0" class="empty-phase">暂无标准轮 Agent</div>
      </div>
    </div>

    <!-- 详情面板（只读） -->
    <div v-if="selectedAgent" class="detail-panel">
      <div class="detail-panel-header">
        <span class="detail-phase-tag" :class="'tag-' + selected.phase">
          {{ selected.phase === 'div' ? '发散轮' : '标准轮' }}
        </span>
        <h3>{{ selectedAgent.name }}</h3>
        <button class="btn btn-ghost" @click="selected = { phase: null, id: null }">关闭</button>
      </div>

      <div class="info-grid">
        <div class="info-item">
          <label>ID</label>
          <span>{{ selectedAgent.id }}</span>
        </div>
        <div class="info-item">
          <label>性格</label>
          <span>{{ selectedAgent.personality }}</span>
        </div>
        <div class="info-item">
          <label>头像</label>
          <span>{{ selectedAgent.avatar_url || '默认' }}</span>
        </div>
      </div>

      <div class="llm-params">
        <h4>LLM 参数</h4>
        <div class="params-grid">
          <div class="param-item">
            <label>Temperature</label>
            <span>{{ selectedAgent.llm_params?.temperature }}</span>
          </div>
          <div class="param-item">
            <label>Top P</label>
            <span>{{ selectedAgent.llm_params?.top_p }}</span>
          </div>
          <div class="param-item">
            <label>Presence Penalty</label>
            <span>{{ selectedAgent.llm_params?.presence_penalty }}</span>
          </div>
          <div class="param-item">
            <label>Frequency Penalty</label>
            <span>{{ selectedAgent.llm_params?.frequency_penalty }}</span>
          </div>
        </div>
      </div>

      <div v-if="selectedAgent.skills_manifest" class="skills-section">
        <h4>技能清单</h4>
        <pre class="skills-display">{{ selectedAgent.skills_manifest }}</pre>
      </div>

      <!-- 标准轮 Agent 评分维度分配 -->
      <div v-if="selected.phase === 'conv'" class="dimensions-section">
        <div class="dimensions-header">
          <h4>评分维度分配</h4>
          <button class="btn-dim-edit" @click="showDimDialog = true" :disabled="isSessionRunning">
            配置维度
          </button>
        </div>
        <div class="dimensions-display">
          <span v-if="!selectedAgent.eval_dimension_keys || selectedAgent.eval_dimension_keys.length === 0" class="dim-all">
            全部维度（未指定）
          </span>
          <span v-else class="dim-tags">
            <span
              v-for="key in selectedAgent.eval_dimension_keys"
              :key="key"
              class="dim-tag"
            >{{ getDimLabel(key) }}</span>
          </span>
        </div>
        <p v-if="isSessionRunning" class="dim-locked-hint">会话运行中，无法修改</p>
      </div>
    </div>

    <!-- 评分维度分配弹窗 -->
    <AgentDimensionDialog
      :visible="showDimDialog"
      :agent="selectedAgent"
      :all-dimensions="allDimensions"
      :phase="selected.phase"
      @close="showDimDialog = false"
      @saved="handleDimSaved"
    />
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useAgentsStore } from '../stores/agents.js'
import { useSessionStore } from '../stores/session.js'
import { useAvatarCache } from '../composables/useAvatarCache.js'
import { dimensionApi } from '../api/index.js'
import AgentDimensionDialog from '../components/AgentDimensionDialog.vue'
import { createLogger } from '@/utils/logger'

const logger = createLogger('AgentConfig')

const agentsStore = useAgentsStore()
const sessionStore = useSessionStore()
const { avatarUrl } = useAvatarCache()
// selected 同时记录所属阶段（div/conv）和 id，因同 id 可能同时存在于两个阶段但配置不同
const selected = ref({ phase: null, id: null })

// 评分维度弹窗状态
const showDimDialog = ref(false)
// 全量评价维度（从 eval_dimensions.json 加载）
const allDimensions = ref([])

const isSessionRunning = computed(() => sessionStore.status === 'running' || sessionStore.status === 'paused')

const selectedAgent = computed(() => {
  if (!selected.value.phase || !selected.value.id) return null
  const list = selected.value.phase === 'div' ? agentsStore.agentsDiv : agentsStore.agentsConv
  return list.find(a => a.id === selected.value.id) || null
})

onMounted(async () => {
  agentsStore.fetchAgents()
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

function getDimLabel(key) {
  const dim = allDimensions.value.find(d => d.key === key)
  return dim ? dim.label : key
}

function handleDimSaved() {
  // 保存成功后无需额外操作，store 已更新
}

function isSelected(phase, id) {
  return selected.value.phase === phase && selected.value.id === id
}

function selectAgent(phase, agent) {
  if (isSelected(phase, agent.id)) {
    selected.value = { phase: null, id: null }
  } else {
    selected.value = { phase, id: agent.id }
  }
}

function onAvatarError(e) { e.target.style.display = 'none' }
</script>

<style scoped>
.agent-config-view {
  padding: 24px;
  height: calc(100vh - 52px);
  overflow-y: auto;
  max-width: 1200px;
  margin: 0 auto;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 24px;
}
.page-header h2 {
  font-size: 20px;
  font-weight: 700;
  color: #1a202c;
}
.hint {
  font-size: 12px;
  color: #8896ab;
}

.agents-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 12px;
  margin-bottom: 8px;
}

/* 阶段分区 */
.phase-section { margin-bottom: 24px; }
.phase-header {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  background: #f7f8fa;
  border: 1px solid #e2e6ec;
  border-radius: 8px;
  margin-bottom: 12px;
}
.phase-header h3 { font-size: 15px; color: #1a202c; margin: 0; font-weight: 600; }
.phase-dot { width: 10px; height: 10px; border-radius: 50%; flex-shrink: 0; }
.phase-dot-div { background: #fadb14; }
.phase-dot-conv { background: #52c41a; }
.phase-header-div { border-left: 3px solid #fadb14; }
.phase-header-conv { border-left: 3px solid #52c41a; }
.phase-count { font-size: 12px; color: #5a6577; font-family: monospace; }
.phase-desc { font-size: 12px; color: #8896ab; margin-left: auto; }

.empty-phase {
  grid-column: 1 / -1;
  padding: 20px;
  text-align: center;
  color: #c9cdd6;
  font-size: 13px;
  font-style: italic;
  border: 1px dashed #e2e6ec;
  border-radius: 6px;
}

.detail-phase-tag {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 4px;
  font-weight: 500;
  margin-right: 8px;
}
.detail-phase-tag.tag-div { background: #fef9e7; color: #fadb14; }
.detail-phase-tag.tag-conv { background: #edf7ee; color: #52c41a; }

.agent-card {
  background: #f7f8fa;
  border: 1px solid #e2e6ec;
  border-radius: 10px;
  padding: 16px;
  cursor: pointer;
  position: relative;
  transition: all 0.2s;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}
.agent-card:hover { border-color: #4f9cf9; }
.agent-card.selected { border-color: #4f9cf9; background: #e8f0fe; }

.card-avatar { width: 56px; height: 56px; border-radius: 50%; overflow: hidden; }
.card-avatar img { width: 100%; height: 100%; object-fit: cover; }
.avatar-default {
  width: 56px; height: 56px; border-radius: 50%;
  background: linear-gradient(135deg, #4f9cf9, #6c5ce7);
  display: flex; align-items: center; justify-content: center;
  font-size: 22px; font-weight: 700; color: white;
}

.card-info { text-align: center; }
.card-name { font-size: 14px; font-weight: 600; color: #1a202c; }
.card-personality { font-size: 12px; color: #8896ab; }
.card-params { font-size: 11px; color: #c9cdd6; font-family: monospace; }

/* 详情面板 */
.detail-panel {
  background: #f7f8fa;
  border: 1px solid #e2e6ec;
  border-radius: 10px;
  padding: 24px;
}
.detail-panel-header {
  display: flex; align-items: center; gap: 12px; margin-bottom: 20px;
}
.detail-panel-header h3 { font-size: 16px; color: #1a202c; flex: 1; }

.info-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-bottom: 20px; }
.info-item { display: flex; flex-direction: column; gap: 4px; }
.info-item label { font-size: 12px; color: #8896ab; }
.info-item span { font-size: 13px; color: #1a202c; }

.llm-params { margin-bottom: 20px; }
.llm-params h4 { font-size: 13px; color: #5a6577; margin-bottom: 12px; }
.params-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
.param-item { display: flex; flex-direction: column; gap: 4px; }
.param-item label { font-size: 12px; color: #8896ab; }
.param-item span { font-size: 13px; color: #1a202c; font-family: monospace; }

.skills-section h4 { font-size: 13px; color: #5a6577; margin-bottom: 8px; }
.skills-display {
  background: #ffffff; border: 1px solid #e2e6ec;
  border-radius: 6px; padding: 12px; color: #1a202c;
  font-size: 13px; font-family: monospace; white-space: pre-wrap;
  max-height: 300px; overflow-y: auto;
}

/* 评分维度分配 */
.dimensions-section { margin-top: 4px; }
.dimensions-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}
.dimensions-header h4 { font-size: 13px; color: #5a6577; margin: 0; }
.btn-dim-edit {
  background: transparent;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  color: #4f9cf9;
  font-size: 11px;
  padding: 4px 10px;
  cursor: pointer;
  transition: all 0.2s;
}
.btn-dim-edit:hover:not(:disabled) {
  border-color: #4f9cf9;
  background: rgba(79, 156, 249, 0.05);
}
.btn-dim-edit:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
.dimensions-display {
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 6px;
  padding: 10px 12px;
  min-height: 36px;
}
.dim-all {
  font-size: 12px;
  color: #8896ab;
  font-style: italic;
}
.dim-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.dim-tag {
  background: #e8f0fe;
  border: 1px solid #93c5fd;
  border-radius: 4px;
  padding: 2px 8px;
  font-size: 11px;
  color: #4f9cf9;
  font-weight: 500;
}
.dim-locked-hint {
  font-size: 11px;
  color: #f59e0b;
  margin: 6px 0 0;
}
</style>
