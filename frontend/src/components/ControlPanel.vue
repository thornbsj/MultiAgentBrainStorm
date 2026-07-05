<template>
  <div class="control-panel">
    <!-- Topic输入区 -->
    <div class="topic-area">
      <input
        v-model="topic"
        class="topic-input"
        placeholder="输入头脑风暴主题，例如：未来10年AI将如何改变教育？"
        :disabled="isRunning || isPaused"
        @keydown.enter="handleStart"
      />
      <div class="topic-extra-btns">
        <button
          class="btn btn-mini btn-desc"
          :class="{ 'has-content': topicDescription.trim() }"
          :disabled="isRunning || isPaused"
          @click="showTopicDescDialog = true"
          :title="topicDescription.trim() ? '已填写主题描述，点击编辑' : '点击添加主题详细描述'"
        >描述主题</button>
        <button
          class="btn btn-mini btn-warm"
          :class="{ 'has-content': warmStartAnchors.trim() }"
          :disabled="isRunning || isPaused"
          @click="showWarmStartDialog = true"
          :title="warmStartAnchors.trim() ? '已填写思维锚点，点击编辑' : '点击添加热启动思维锚点'"
        >热启动</button>
        <button
          class="btn btn-mini btn-gen-agent"
          :disabled="isRunning || isPaused || !topic.trim()"
          :title="!topic.trim() ? '请先输入主题' : '根据主题智能生成一组 AI Agent 角色及其 Skill 文件'"
          @click="handleOpenAgentGenerate"
        >⚡ 智能 Agent</button>
      </div>
    </div>

    <!-- 控制按钮 -->
    <div class="btn-area">
      <button
        class="btn btn-success"
        :disabled="isRunning || isPaused || !topic.trim()"
        @click="handleStart"
      >开始</button>

      <button
        class="btn btn-auto-mode"
        :disabled="isRunning || isPaused || !topic.trim()"
        @click="handleStartAutoMode"
        :title="!topic.trim() ? '请先输入主题' : 'Auto 模式：自动生成描述、评分维度和 Agent 后启动'"
      >Auto 模式</button>

      <button
        class="btn btn-danger"
        :disabled="sessionStore.status === 'idle'"
        @click="handleReset"
      >重置</button>

      <button
        class="btn btn-ghost btn-snapshot"
        @click="handleSaveSnapshot"
        :disabled="!sessionStore.sessionId || !debugStore.waitingStep"
        :title="!debugStore.waitingStep ? '仅调试模式暂停时可保存快照' : '保存当前会话的完整快照'"
      >保存快照</button>

      <button
        class="btn btn-ghost btn-snapshot"
        @click="snapshotManager?.handleOpenSnapshotDialog()"
        :disabled="configBar?.autoMode || (sessionStore.status !== 'idle' && !debugStore.waitingStep)"
        :title="configBar?.autoMode ? '自动模式不支持加载快照' : (sessionStore.status !== 'idle' && !debugStore.waitingStep) ? '仅在空闲或等待下一步时可加载快照' : '加载快照恢复会话'"
      >加载快照</button>

      <button
        v-if="isRunning"
        class="btn btn-ghost"
        @click="handleForceNextPhase"
      >强制下一阶段</button>

      <button
        class="btn btn-primary"
        :disabled="!debugStore.waitingStep"
        @click="handleStep"
        :title="debugStore.waitingStep ? `当前暂停于：${debugStore.currentPauseLabel}` : '仅调试模式暂停时可点击'"
      >
        下一步<span v-if="debugStore.waitingStep && debugStore.currentPauseLabel" class="step-label">({{ debugStore.currentPauseLabel }})</span>
      </button>
    </div>

    <!-- 配置区 + 状态栏 -->
    <ConfigBar ref="configBar" v-model="config" :topic="topic" />

    <!-- 快照管理 -->
    <SnapshotManager
      ref="snapshotManager"
      v-model:visible="showSnapshotDialog"
      :auto-mode="configBar?.autoMode ?? false"
    />

    <!-- 主题描述弹窗 -->
    <TopicDescDialog
      :visible="showTopicDescDialog"
      :topic="topic"
      v-model="topicDescription"
      @close="showTopicDescDialog = false"
    />

    <!-- 热启动弹窗 -->
    <WarmStartDialog
      :visible="showWarmStartDialog"
      :topic="topic"
      :topic-description="topicDescription"
      v-model="warmStartAnchors"
      @close="showWarmStartDialog = false"
    />

    <!-- 智能 Agent 生成对话框 -->
    <AgentGenerateDialog
      :visible="showAgentGenerateDialog"
      :topic="topic"
      :topic-description="topicDescription"
      :eval-dimensions="config.eval_dimensions"
      @close="showAgentGenerateDialog = false"
      @generated="handleAgentGenerated"
    />

    <!-- Auto 模式向导 -->
    <AutoWizard
      ref="autoWizard"
      v-model:visible="showAutoWizard"
      :topic="topic"
      v-model:topic-description="topicDescription"
      v-model:warm-start-anchors="warmStartAnchors"
      :config="config"
      @close="handleAutoWizardClose"
      @start="handleAutoStart"
      @open-agent-generate="handleAutoOpenAgentGenerate"
      @open-dimension-config="handleAutoOpenDimensionConfig"
      @open-warm-start="showWarmStartDialog = true"
    />
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import { useSessionStore } from '../stores/session.js'
import { useAgentsStore } from '../stores/agents.js'
import { useGraphStore } from '../stores/graph.js'
import { useDebugStore } from '../stores/debug.js'
import { sessionApi, snapshotApi } from '../api/index.js'
import { createLogger } from '../utils/logger.js'

const logger = createLogger('ControlPanel')
import ConfigBar from './ConfigBar.vue'
import SnapshotManager from './SnapshotManager.vue'
import AutoWizard from './AutoWizard.vue'
import AgentGenerateDialog from './AgentGenerateDialog.vue'
import TopicDescDialog from './TopicDescDialog.vue'
import WarmStartDialog from './WarmStartDialog.vue'

const sessionStore = useSessionStore()
const agentsStore = useAgentsStore()
const graphStore = useGraphStore()
const debugStore = useDebugStore()

// ── Sub-component refs ──
const configBar = ref(null)
const snapshotManager = ref(null)
const autoWizard = ref(null)

// ── Local state ──
const topic = ref('')
const topicDescription = ref('')
const warmStartAnchors = ref('')
const config = ref({})

const showTopicDescDialog = ref(false)
const showWarmStartDialog = ref(false)
const showSnapshotDialog = ref(false)
const showAgentGenerateDialog = ref(false)
const showAutoWizard = ref(false)

// ── Computed (read from ConfigBar) ──
const isRunning = computed(() => sessionStore.status === 'running')
const isPaused = computed(() => sessionStore.status === 'paused')

// ── 校验标准轮 Agent 的 eval_dimension_keys 是否与当前评价维度匹配 ──
function validateAgentDimensions(evalDimensions) {
  const result = { ok: true, warnings: [], errors: [] }
  const currentDimKeys = new Set((evalDimensions || []).map(d => d.key))
  if (currentDimKeys.size === 0) return result

  const convAgents = agentsStore.agentsConv || []
  for (const agent of convAgents) {
    const agentKeys = agent.eval_dimension_keys || []
    if (agentKeys.length === 0) continue

    const invalidKeys = agentKeys.filter(k => !currentDimKeys.has(k))
    const validKeys = agentKeys.filter(k => currentDimKeys.has(k))

    if (validKeys.length === 0) {
      result.errors.push(`Agent「${agent.name}」配置的评价维度(${agentKeys.join(', ')})在当前评分维度中均不存在，请调整配置`)
      result.ok = false
    } else if (invalidKeys.length > 0) {
      result.warnings.push(`Agent「${agent.name}」配置了当前评价维度以外的维度: ${invalidKeys.join(', ')}，这些维度将被忽略`)
    }
  }
  return result
}

// ── 启动会话 ──
async function handleStart() {
  if (!topic.value.trim() || isRunning.value) return

  const validation = validateAgentDimensions(config.value.eval_dimensions)
  if (!validation.ok) {
    alert('标准轮 Agent 维度配置错误：\n\n' + validation.errors.join('\n'))
    return
  }
  if (validation.warnings.length > 0) {
    const proceed = confirm('标准轮 Agent 维度配置警告：\n\n' + validation.warnings.join('\n') + '\n\n是否继续？')
    if (!proceed) return
  }

  // 先捕获用户当前设置，避免 reset() 后被默认值覆盖
  const userConfig = { ...config.value }

  // 跳过 sessionConfig watch 同步（reset 会用默认值替换 sessionConfig，
  // 若不跳过，watch 会把 config.value 也改成默认值）
  configBar.value?.skipConfigSyncStart()
  try {
    sessionStore.reset()
    graphStore.reset()
    debugStore.reset()
    sessionStore.setTopic(topic.value)
    sessionStore.setStatus('running')
    sessionStore.setSessionConfig(userConfig)
  } finally {
    configBar.value?.skipConfigSyncEnd()
  }

  try {
    const resp = await sessionApi.start({
      ...userConfig,
      topic: topic.value,
      topic_description: topicDescription.value,
      warm_start_anchors: warmStartAnchors.value,
      enable_explicit_cache: debugStore.explicitCacheEnabled
    })
    if (resp && resp.data && resp.data.session_id) {
      sessionStore.setSessionId(resp.data.session_id)
    }
  } catch (e) {
    sessionStore.setStatus('idle')
    logger.error('Start failed:', e)
  }
}

// ── 快照操作 ──
async function handleSaveSnapshot() {
  if (!sessionStore.sessionId || !debugStore.waitingStep) {
    alert('仅在调试模式等待下一步时可保存快照')
    return
  }

  try {
    const snapshotName = prompt('请输入快照名称（可选，留空则自动生成）：')
    const response = await snapshotApi.save(sessionStore.sessionId, snapshotName || '')
    const result = response.data
    alert(result.message || '快照已保存')
    logger.debug('Snapshot saved:', result)
  } catch (e) {
    logger.error('Save snapshot failed:', e)
    alert('保存快照失败: ' + (e.message || e))
  }
}

// ── Agent 生成 ──
function handleOpenAgentGenerate() {
  if (!topic.value.trim()) {
    alert('请先输入头脑风暴主题')
    return
  }
  if (isRunning.value || isPaused.value) {
    alert('请先结束当前会话')
    return
  }
  showAgentGenerateDialog.value = true
}

async function handleAgentGenerated() {
  try {
    await agentsStore.reloadAgents()
    sessionStore.addBubble({
      type: 'system',
      content: '✓ 智能 Agent 已生成并注入系统',
      timestamp: new Date().toISOString()
    })
  } catch (e) {
    logger.error('Reload agents after generation failed:', e)
  }
  // 如果是 auto 模式，通知向导进入下一步
  if (autoWizard.value?.isWizardActive()) {
    autoWizard.value.handleAgentGenerated()
  }
}

// ── Auto 模式 ──
function handleStartAutoMode() {
  if (!topic.value.trim() || isRunning.value || isPaused.value) return
  showAutoWizard.value = true
  autoWizard.value?.startWizard()
}

function handleAutoWizardClose() {
  showAutoWizard.value = false
}

function handleAutoStart() {
  showAutoWizard.value = false
  handleStart()
}

function handleAutoOpenAgentGenerate() {
  showAgentGenerateDialog.value = true
}

function handleAutoOpenDimensionConfig() {
  configBar.value?.openDimensionConfig()
}

// ── 其他操作 ──
async function handleReset() {
  try {
    await sessionApi.reset()
    sessionStore.reset()
    graphStore.reset()
    debugStore.reset()
    snapshotManager.value?.clearPendingResume?.()
    topic.value = ''
    topicDescription.value = ''
    warmStartAnchors.value = ''
  } catch (e) { logger.error(e) }
}

async function handleForceNextPhase() {
  try {
    await sessionApi.control('force_next_phase')
  } catch (e) { logger.error('Force next phase failed:', e) }
}

async function handleStep() {
  if (!debugStore.waitingStep) return
  if (snapshotManager.value?.hasPendingResume()) {
    await snapshotManager.value.doResumeSnapshot()
  } else {
    try {
      // 构建观点数量配置（始终传递当前值，以便 debug 暂停时修改生效）
      const strategyConfig = {
        diverge_max_original: config.value.diverge_max_original,
        diverge_max_derivative: config.value.diverge_max_derivative,
        deep_cultivate_max_derivative: config.value.deep_cultivate_max_derivative,
        deep_cultivate_max_original: config.value.deep_cultivate_max_original,
      }
      const resp = await sessionApi.step(sessionStore.sessionId, configBar.value?.autoMode ?? false, strategyConfig)
      if (resp.data?.status === 'no_pending_step') {
        debugStore.setWaiting(false, '', '')
      }
    } catch (e) {
      logger.error('Step failed:', e)
      if (e.response?.status === 400) {
        debugStore.setWaiting(false, '', '')
      }
    }
  }
}
</script>

<style scoped>
.control-panel {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 16px;
  height: 100%;
  overflow-x: auto;
  overflow-y: hidden;
  flex-wrap: nowrap;
}

.topic-area {
  flex: 0 0 280px;
  min-width: 240px;
}
.topic-input {
  width: 100%;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  padding: 6px 10px;
  color: #1a202c;
  font-size: 13px;
  outline: none;
  transition: border-color 0.2s;
}
.topic-input:focus { border-color: #4f9cf9; }
.topic-input:disabled { opacity: 0.5; cursor: not-allowed; }
.topic-input::placeholder { color: gray; }

.topic-extra-btns {
  display: flex;
  gap: 4px;
  margin-top: 4px;
}
.btn-mini {
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 3px;
  padding: 2px 8px;
  font-size: 10px;
  color: #5a6577;
  cursor: pointer;
  transition: all 0.2s;
  white-space: nowrap;
}
.btn-mini:hover:not(:disabled) {
  border-color: #4f9cf9;
  color: #374151;
}
.btn-mini:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
.btn-mini.has-content {
  border-color: #86efac;
  color: #52c41a;
  background: #f0fdf4;
}
.btn-desc.has-content {
  border-color: #93c5fd;
  color: #4f9cf9;
  background: #eff6ff;
}
.btn-warm.has-content {
  border-color: #fcd34d;
  color: #faad14;
  background: #fffbeb;
}
.btn-gen-agent {
  border-color: #c4b5fd;
  color: #8b5cf6;
  background: linear-gradient(135deg, #f5f3ff, #ede9fe);
}
.btn-gen-agent:hover:not(:disabled) {
  border-color: #a78bfa;
  color: #7c3aed;
  background: linear-gradient(135deg, #ede9fe, #ddd6fe);
}
.btn-gen-agent:disabled {
  color: #c4b5fd;
  background: #f9fafb;
}

.btn-area {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
  align-items: center;
  flex-wrap: wrap;
  max-width: 1000px;
}

/* Auto 模式按钮 */
.btn-auto-mode {
  background: linear-gradient(135deg, #f59e0b, #d97706);
  color: #ffffff;
  border: 1px solid #fbbf24;
  border-radius: 4px;
  padding: 5px 10px;
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s;
  white-space: nowrap;
}
.btn-auto-mode:hover:not(:disabled) {
  background: linear-gradient(135deg, #fbbf24, #f59e0b);
}
.btn-auto-mode:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.step-label {
  margin-left: 3px;
  font-size: 10px;
  opacity: 0.8;
}
.btn-snapshot {
  font-size: 12px;
  padding: 6px 12px;
}
</style>
