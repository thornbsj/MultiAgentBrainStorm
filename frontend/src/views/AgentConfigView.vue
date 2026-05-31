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
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useAgentsStore } from '../stores/agents.js'
import { useAvatarCache } from '../composables/useAvatarCache.js'

const agentsStore = useAgentsStore()
const { avatarUrl } = useAvatarCache()
// selected 同时记录所属阶段（div/conv）和 id，因同 id 可能同时存在于两个阶段但配置不同
const selected = ref({ phase: null, id: null })

const selectedAgent = computed(() => {
  if (!selected.value.phase || !selected.value.id) return null
  const list = selected.value.phase === 'div' ? agentsStore.agentsDiv : agentsStore.agentsConv
  return list.find(a => a.id === selected.value.id) || null
})

onMounted(() => agentsStore.fetchAgents())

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
</style>
