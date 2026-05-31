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
        class="btn btn-danger"
        :disabled="sessionStore.status === 'idle'"
        @click="handleReset"
      >重置</button>


      <button
        class="btn btn-snapshot"
        @click="handleSaveSnapshot"
        :disabled="!sessionStore.sessionId || !debugStore.waitingStep"
        :title="!debugStore.waitingStep ? '仅调试模式暂停时可保存快照' : '保存当前会话的完整快照'"
      >保存快照</button>

      <button
        class="btn btn-snapshot-load"
        @click="handleOpenSnapshotDialog"
        :disabled="autoMode || (sessionStore.status !== 'idle' && !debugStore.waitingStep)"
        :title="autoMode ? '自动模式不支持加载快照' : (sessionStore.status !== 'idle' && !debugStore.waitingStep) ? '仅在空闲或等待下一步时可加载快照' : '加载快照恢复会话'"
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


    <!-- 配置区 -->
    <div class="config-area">
      <label class="config-item">
        <span>发散轮最大轮次</span>
        <input type="number" v-model.number="config.max_div_rounds" min="1" max="10" :disabled="isRunning || isPaused" />
      </label>
      <label class="config-item">
        <span>最大论点数</span>
        <input type="number" v-model.number="config.max_raw_ideas" min="5" max="999" :disabled="isRunning || isPaused" />
      </label>
      <label class="config-item">
        <span>记忆窗口</span>
        <input type="number" v-model.number="config.working_memory_window" min="1" max="10" :disabled="isRunning || isPaused" />
      </label>
      <label class="config-item">
        <span>相似度阈值</span>
        <input type="number" v-model.number="config.conclusion_similarity_threshold" min="0.5" max="1.0" step="0.05" :disabled="isRunning || isPaused" />
      </label>
      <label class="config-item debug-toggle">
        <span>自动模式</span>
        <input type="checkbox" v-model="autoMode" :disabled="(isRunning || isPaused) && !debugStore.waitingStep" />
      </label>
      <label class="config-item traversal-order">
        <span>遍历顺序</span>
        <div class="traversal-radio-group">
          <label class="radio-inline">
            <input
              type="radio"
              value="bottom_up"
              v-model="config.eval_traversal_order"
              :disabled="isRunning || isPaused"
              title="从下往上"
            />
            <span>从下往上</span>
          </label>
          <label class="radio-inline">
            <input
              type="radio"
              value="top_down"
              v-model="config.eval_traversal_order"
              :disabled="isRunning || isPaused"
              title="从上往下"
            />
            <span>从上往下</span>
          </label>
        </div>
      </label>
      <!-- 评分维度配置 -->
      <div class="config-item">
        <button class="btn-dim-config" @click="showDimensionConfigDialog = true" title="管理评分维度配置">评分维度</button>
        <span class="dim-count">{{ config.eval_dimensions.length }}项</span>
      </div>
    </div>

    <!-- 状态栏 -->
    <div class="status-bar">
      <span class="phase-badge" :class="phaseClass">{{ phaseLabel }}</span>
      <span v-if="sessionStore.currentTopic" class="current-topic">
        当前：{{ sessionStore.currentTopic }}
      </span>
      <span v-if="sessionStore.tokenStats.llmCalls > 0" class="token-info">
        Tokens: {{ formatNumber(sessionStore.tokenStats.totalTokens) }}
        <span class="token-detail">
          (In: {{ formatNumber(sessionStore.tokenStats.promptTokens) }}
          / Out: {{ formatNumber(sessionStore.tokenStats.completionTokens) }})
        </span>
        · LLM调用: {{ sessionStore.tokenStats.llmCalls }}
      </span>
    </div>

    <!-- 快照选择对话框 -->
    <div v-if="showSnapshotDialog" class="modal-overlay" @click.self="showSnapshotDialog = false">
      <div class="modal-content snapshot-modal">
        <div class="modal-header">
          <h3>加载快照</h3>
          <button class="modal-close" @click="showSnapshotDialog = false">×</button>
        </div>
        <div class="modal-body">
          <div v-if="loadingSnapshots" class="loading">加载中...</div>
          <div v-else-if="snapshots.length === 0" class="empty">没有找到快照</div>
          <div v-else class="snapshot-list">
            <div
              v-for="snap in snapshots"
              :key="snap.snapshot_name"
              class="snapshot-item"
              :class="{ selected: selectedSnapshot === snap.snapshot_name && selectedSnapshotSessionId === snap.session_id }"
              @click="selectedSnapshot = snap.snapshot_name; selectedSnapshotSessionId = snap.session_id"
            >
              <div class="snapshot-name">{{ snap.snapshot_name }}</div>
              <div class="snapshot-time">{{ formatTime(snap.created_at) }}</div>
              <div class="snapshot-info">
                阶段: {{ snap.state_summary?.phase || '-' }}
                · 轮次: {{ snap.state_summary?.round || 0 }}
              </div>
              <div class="snapshot-stats">
                图谱: {{ snap.stats?.graph_nodes_count || 0 }} 节点
                · LLM: {{ snap.stats?.llm_calls_count || 0 }} 次
              </div>
            </div>
          </div>
        </div>
        <div class="modal-footer">
          <button class="btn btn-ghost" @click="showSnapshotDialog = false">取消</button>
          <button
            class="btn btn-primary"
            :disabled="!selectedSnapshot"
            @click="handleLoadSnapshot"
          >加载选中快照</button>
        </div>
      </div>
    </div>

    <!-- 主题描述弹窗 -->
    <div v-if="showTopicDescDialog" class="modal-overlay" @click.self="showTopicDescDialog = false">
      <div class="modal-content text-modal">
        <div class="modal-header">
          <h3>描述主题</h3>
          <button class="modal-close" @click="showTopicDescDialog = false">×</button>
        </div>
        <div class="modal-body">
          <textarea
            v-model="topicDescription"
            class="modal-textarea"
            placeholder="可以输入对主题的详细描述、补充定义、对Agent的额外要求等……&#10;例如：&#10;• 请重点关注K-12教育领域，而非高等教育&#10;• 每个Agent应从自己的专业角度出发&#10;• 考虑技术可行性和社会影响"
            rows="6"
          ></textarea>
        </div>
        <div class="modal-footer">
          <button class="btn btn-ghost" @click="topicDescription = ''; showTopicDescDialog = false">清空</button>
          <button class="btn btn-primary" @click="showTopicDescDialog = false">确定</button>
        </div>
      </div>
    </div>

    <!-- 热启动弹窗 -->
    <div v-if="showWarmStartDialog" class="modal-overlay" @click.self="showWarmStartDialog = false">
      <div class="modal-content text-modal">
        <div class="modal-header">
          <h3>热启动 - 思维锚点</h3>
          <button class="modal-close" @click="showWarmStartDialog = false">×</button>
        </div>
        <div class="modal-body">
          <p class="modal-hint">当发散轮刚开始、没有历史发言时，这些思维锚点将作为「基准样例」提供给Agent以避免冷启动。锚点本身不会进入知识图谱。</p>
          <textarea
            v-model="warmStartAnchors"
            class="modal-textarea"
            placeholder="输入预设的思维锚点，帮助Agent快速进入讨论状态……&#10;例如：&#10;• 可以从个性化学习路径的角度思考&#10;• AI教师与人类教师的分工协作是一个有趣的方向&#10;• 注意教育公平性和数字鸿沟问题"
            rows="6"
          ></textarea>
        </div>
        <div class="modal-footer">
          <button class="btn btn-ghost" @click="warmStartAnchors = ''; showWarmStartDialog = false">清空</button>
          <button class="btn btn-primary" @click="showWarmStartDialog = false">确定</button>
        </div>
      </div>
    </div>

    <!-- 评分维度持久化配置对话框 -->
    <DimensionConfigDialog
      :visible="showDimensionConfigDialog"
      @close="showDimensionConfigDialog = false"
      @saved="handleDimensionSaved"
    />
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import { useSessionStore } from '../stores/session.js'
import { useAgentsStore } from '../stores/agents.js'
import { useGraphStore } from '../stores/graph.js'
import { useDebugStore } from '../stores/debug.js'
import { sessionApi, snapshotApi, dimensionApi } from '../api/index.js'
import DimensionConfigDialog from './DimensionConfigDialog.vue'

const sessionStore = useSessionStore()
const agentsStore = useAgentsStore()
const graphStore = useGraphStore()
const debugStore = useDebugStore()

const topic = ref('')
const topicDescription = ref('')
const warmStartAnchors = ref('')  // 热启动思维锚点

const pendingSnapshotResume = ref(null) // { sid, snapshotName } — set after load, cleared on first handleStep

// 弹窗状态
const showTopicDescDialog = ref(false)
const showWarmStartDialog = ref(false)

// 快照相关状态
const showSnapshotDialog = ref(false)
const snapshots = ref([])
const selectedSnapshot = ref('')
const selectedSnapshotSessionId = ref('')  // 快照原始的 session_id
const loadingSnapshots = ref(false)

// 评分维度持久化配置对话框
const showDimensionConfigDialog = ref(false)

const CONFIG_STORAGE_KEY = 'aibrainstorm_user_config'

function loadPersistedConfig() {
  try {
    const raw = localStorage.getItem(CONFIG_STORAGE_KEY)
    if (raw) {
      const saved = JSON.parse(raw)
      console.log('[ControlPanel] Loaded persisted config from localStorage:', saved)
      return saved
    }
  } catch (e) {
    console.warn('[ControlPanel] Failed to load persisted config:', e)
  }
  return null
}

function persistConfig(cfg) {
  try {
    // 不持久化 eval_dimensions（复杂对象，由后端独立管理）
    const { eval_dimensions, ...rest } = cfg
    localStorage.setItem(CONFIG_STORAGE_KEY, JSON.stringify(rest))
  } catch (e) {
    console.warn('[ControlPanel] Failed to persist config:', e)
  }
}

const persisted = loadPersistedConfig()
const defaults = {
  max_div_rounds: 3,
  max_raw_ideas: 15,
  working_memory_window: 3,
  conclusion_similarity_threshold: 0.85,
  debug_mode: true,
  agent_ids_div: [],
  agent_ids_conv: [],
  eval_traversal_order: 'bottom_up',
  conv_guidance: '',
  eval_dimensions: []
}
const config = ref({ ...defaults, ...persisted })

// 当用户修改配置时，自动持久化到 localStorage
watch(
  () => ({ ...config.value }),
  (cfg) => {
    persistConfig(cfg)
  },
  { deep: true }
)

onMounted(async () => {
  try {
    const resp = await dimensionApi.get()
    const dimensions = resp.data.dimensions || []
    if (dimensions.length > 0) {
      config.value.eval_dimensions = dimensions
    }
  } catch (e) {
    console.error('加载持久化维度配置失败:', e)
  }
})

async function handleDimensionSaved() {
  try {
    const resp = await dimensionApi.get()
    const dimensions = resp.data.dimensions || []
    config.value.eval_dimensions = dimensions
    sessionStore.setSessionConfig({ eval_dimensions: dimensions })
  } catch (e) {
    console.error('加载维度配置失败:', e)
  }
}

// 当 Agent 列表加载后，同步到 config.value（用于提交给后端）
watch(
  () => sessionStore.sessionConfig?.agent_ids_div,
  (ids) => {
    if (ids && ids.length > 0) {
      config.value.agent_ids_div = ids
    }
  }
)

watch(
  () => sessionStore.sessionConfig?.agent_ids_conv,
  (ids) => {
    if (ids && ids.length > 0) {
      config.value.agent_ids_conv = ids
    }
  }
)

// 当 sessionStore 中的配置参数变化时，同步到 config.value
// 这样在后端返回会话状态时，前端配置可以自动更新
// 注意：在 reset() 期间需要暂停同步，避免默认值覆盖用户设置
let skipConfigSync = false

watch(
  () => sessionStore.sessionConfig,
  (sessionCfg) => {
    if (skipConfigSync) return
    if (!sessionCfg) return
    // 同步所有配置参数（不包括 agent_ids，上面已有专门的 watch）
    if (sessionCfg.max_div_rounds !== undefined) {
      config.value.max_div_rounds = sessionCfg.max_div_rounds
    }
    if (sessionCfg.max_raw_ideas !== undefined) {
      config.value.max_raw_ideas = sessionCfg.max_raw_ideas
    }
    if (sessionCfg.working_memory_window !== undefined) {
      config.value.working_memory_window = sessionCfg.working_memory_window
    }
    if (sessionCfg.conclusion_similarity_threshold !== undefined) {
      config.value.conclusion_similarity_threshold = sessionCfg.conclusion_similarity_threshold
    }
    if (sessionCfg.debug_mode !== undefined) {
      config.value.debug_mode = sessionCfg.debug_mode
    }
    if (sessionCfg.eval_traversal_order !== undefined) {
      config.value.eval_traversal_order = sessionCfg.eval_traversal_order
    }
    if (sessionCfg.conv_guidance !== undefined) {
      config.value.conv_guidance = sessionCfg.conv_guidance
    }
    if (sessionCfg.eval_dimensions && sessionCfg.eval_dimensions.length > 0) {
      config.value.eval_dimensions = sessionCfg.eval_dimensions
    }
  },
  { deep: true, immediate: true }
)

const isRunning = computed(() => sessionStore.status === 'running')
const isPaused = computed(() => sessionStore.status === 'paused')

// 自动模式 = !debug_mode（反向绑定）
const autoMode = computed({
  get: () => !config.value.debug_mode,
  set: (val) => { config.value.debug_mode = !val }
})

const phaseLabels = {
  idle: '就绪',
  divergence: '发散轮',
  convergence: '标准轮',
  done: '已完成'
}

const phaseLabel = computed(() => phaseLabels[sessionStore.phase] || '就绪')
const phaseClass = computed(() => `phase-${sessionStore.phase || 'idle'}`)

async function handleStart() {
  if (!topic.value.trim() || isRunning.value) return
  // 先捕获用户当前设置，避免 reset() 后被默认值覆盖
  const userConfig = { ...config.value }

  // 跳过 sessionConfig watch 同步（reset 会用默认值替换 sessionConfig，
  // 若不跳过，watch 会把 config.value 也改成默认值）
  skipConfigSync = true
  try {
    sessionStore.reset()
    graphStore.reset()
    debugStore.reset()
    sessionStore.setTopic(topic.value)
    sessionStore.setStatus('running')
    // 用用户配置覆盖 sessionConfig（reset 已将其重置为默认）
    sessionStore.setSessionConfig(userConfig)
  } finally {
    skipConfigSync = false
  }

  try {
    const resp = await sessionApi.start({
      ...userConfig,
      topic: topic.value,
      topic_description: topicDescription.value,
      warm_start_anchors: warmStartAnchors.value
    })
    if (resp && resp.data && resp.data.session_id) {
      sessionStore.setSessionId(resp.data.session_id)
    }
  } catch (e) {
    sessionStore.setStatus('idle')
    console.error('Start failed:', e)
  }
}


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
    console.log('Snapshot saved:', result)
  } catch (e) {
    console.error('Save snapshot failed:', e)
    alert('保存快照失败: ' + (e.message || e))
  }
}

async function loadSnapshots() {
  loadingSnapshots.value = true
  try {
    const response = await snapshotApi.list()
    const result = response.data
    snapshots.value = result.snapshots || []
    console.log('Loaded snapshots:', result)
  } catch (e) {
    console.error('Load snapshots failed:', e)
    alert('加载快照列表失败: ' + (e.message || e))
  } finally {
    loadingSnapshots.value = false
  }
}

function handleOpenSnapshotDialog() {
  if (autoMode.value) {
    alert('自动模式不支持加载快照')
    return
  }
  if (sessionStore.status !== 'idle' && !debugStore.waitingStep) {
    alert('仅在空闲或等待下一步时可加载快照')
    return
  }
  showSnapshotDialog.value = true
}

async function handleLoadSnapshot() {
  if (!selectedSnapshot.value) {
    alert('请选择一个快照')
    return
  }
  
  if (!confirm('加载快照将覆盖当前会话状态，是否继续？')) {
    return
  }
  
  try {
    const snapName = selectedSnapshot.value
    const loadResp = await snapshotApi.load(selectedSnapshotSessionId.value, snapName)
    const loadResult = loadResp.data
    console.log('Snapshot loaded:', loadResult)

    const sid = loadResult.session_state?.session_id || sessionStore.sessionId
    const phase = loadResult.session_state?.phase || ''

    // 关闭对话框
    showSnapshotDialog.value = false
    selectedSnapshot.value = ''

    // 更新前端状态
    sessionStore.setSessionId(sid)
    sessionStore.setStatus('running')
    if (phase) sessionStore.setPhase(phase)
    if (loadResult.session_state?.sorted_topics) {
      sessionStore.setSortedTopics(loadResult.session_state.sorted_topics)
    }

    // 从后端同步完整配置（包括 max_div_rounds 等参数）
    await sessionStore.syncSessionState(sessionApi)

    // 进入步进等待，用户必须点击"下一步"才会真正 resume
    pendingSnapshotResume.value = { sid, snapshotName: snapName }
    debugStore.setWaiting(true, 'snapshot_loaded', phase)
    sessionStore.addBubble({
      type: 'system',
      content: '快照已加载，请点击"下一步"开始执行',
      timestamp: new Date().toISOString()
    })
  } catch (e) {
    console.error('Load snapshot failed:', e)
    alert('操作失败: ' + (e.response?.data?.detail || e.message || e))
  }
}

function formatTime(isoString) {
  if (!isoString) return '-'
  const date = new Date(isoString)
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit'
  })
}

function formatNumber(num) {
  if (num >= 1000) {
    return (num / 1000).toFixed(1) + 'K'
  }
  return num.toString()
}

// 监听快照对话框打开，加载快照列表
watch(showSnapshotDialog, (newVal) => {
  if (newVal) {
    selectedSnapshot.value = ''
    selectedSnapshotSessionId.value = ''  // 重置 session_id
    loadSnapshots()
  }
})


async function handleReset() {
  try {
    await sessionApi.reset()
    sessionStore.reset()
    graphStore.reset()
    topic.value = ''
    topicDescription.value = ''
    warmStartAnchors.value = ''
  } catch (e) { console.error(e) }
}

async function handleForceNextPhase() {
  try {
    await sessionApi.control('force_next_phase')
  } catch (e) { console.error('Force next phase failed:', e) }
}

async function handleStep() {
  if (!debugStore.waitingStep) return
  if (pendingSnapshotResume.value) {
    const { sid, snapshotName } = pendingSnapshotResume.value
    pendingSnapshotResume.value = null
    debugStore.setWaiting(false, '', '')
    try {
      await snapshotApi.resume(sid, snapshotName)
    } catch (e) {
      console.error('Resume snapshot failed:', e)
      alert('恢复快照失败: ' + (e.response?.data?.detail || e.message || e))
    }
  } else {
    try {
      const resp = await sessionApi.step(sessionStore.sessionId, autoMode.value)
      if (resp.data?.status === 'no_pending_step') {
        debugStore.setWaiting(false, '', '')
      }
    } catch (e) {
      console.error('Step failed:', e)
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

.btn-area {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
  align-items: center;
  flex-wrap: wrap;
  max-width: 1000px;
}

.btn-convergence {
  background: linear-gradient(135deg, #34d399, #10b981);
  color: #ffffff;
  border: 1px solid #6ee7b7;
  border-radius: 4px;
  padding: 5px 10px;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
  white-space: nowrap;
}
.btn-convergence:hover:not(:disabled) {
  background: linear-gradient(135deg, #6ee7b7, #34d399);
}
.btn-convergence:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}


.config-area {
  display: flex;
  gap: 10px;
  flex-shrink: 0;
  border-left: 1px solid #e2e6ec;
  padding-left: 12px;
  align-items: center;
}
.config-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
  font-size: 10px;
  color: #8896ab;
}
.config-item input[type="number"] {
  width: 50px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 3px;
  padding: 3px 5px;
  color: #1a202c;
  font-size: 12px;
  outline: none;
  text-align: center;
}
.config-item input[type="number"]:disabled { opacity: 0.4; }

.debug-toggle { cursor: pointer; }
.debug-toggle input[type="checkbox"] {
  width: 14px;
  height: 14px;
  cursor: pointer;
  accent-color: #faad14;
}

.traversal-order {
  cursor: pointer;
}
.traversal-radio-group {
  display: flex;
  gap: 4px;
}
.radio-inline {
  display: flex;
  align-items: center;
  gap: 2px;
  font-size: 11px;
  color: #5a6577;
  cursor: pointer;
}
.radio-inline input[type="radio"] {
  width: 12px;
  height: 12px;
  cursor: pointer;
  accent-color: #4f9cf9;
}
.radio-inline input[type="radio"]:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
.step-label {
  margin-left: 3px;
  font-size: 10px;
  opacity: 0.8;
}

.status-bar {
  display: flex;
  flex-direction: column;
  gap: 3px;
  flex-shrink: 0;
  border-left: 1px solid #e2e6ec;
  padding-left: 12px;
  min-width: 100px;
}
.phase-badge {
  font-size: 11px;
  padding: 2px 6px;
  border-radius: 3px;
  font-weight: 500;
  white-space: nowrap;
}
.phase-idle { background: #edf0f4; color: #8896ab; }
.phase-divergence { background: #fef9c3; color: #a16207; }
.phase-convergence { background: #d1fae5; color: #15803d; }
.phase-done { background: #dbeafe; color: #2563eb; }

.current-topic {
  font-size: 10px;
  color: #5a6577;
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.token-info {
  font-size: 10px;
  color: #52c41a;
  white-space: nowrap;
}
.token-detail {
  font-size: 9px;
  color: #8896ab;
}

/* 快照按钮样式 */
.btn-snapshot {
  background: linear-gradient(135deg, #a78bfa, #8b5cf6);
  color: #ffffff;
  border: 1px solid #c4b5fd;
  border-radius: 4px;
  padding: 5px 10px;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
  white-space: nowrap;
}
.btn-snapshot:hover:not(:disabled) {
  background: linear-gradient(135deg, #c4b5fd, #a78bfa);
}
.btn-snapshot:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.btn-snapshot-load {
  background: linear-gradient(135deg, #60a5fa, #3b82f6);
  color: #ffffff;
  border: 1px solid #93c5fd;
  border-radius: 4px;
  padding: 5px 10px;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
  white-space: nowrap;
}
.btn-snapshot-load:hover:not(:disabled) {
  background: linear-gradient(135deg, #93c5fd, #60a5fa);
}

/* 快照对话框样式 */
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.35);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.modal-content {
  background: #ffffff;
  border-radius: 8px;
  max-width: 600px;
  width: 90%;
  max-height: 80vh;
  display: flex;
  flex-direction: column;
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.15);
}

.snapshot-modal .modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 20px;
  border-bottom: 1px solid #e2e6ec;
}

.snapshot-modal .modal-header h3 {
  margin: 0;
  color: #1a202c;
  font-size: 16px;
}

.modal-close {
  background: none;
  border: none;
  color: #8896ab;
  font-size: 24px;
  cursor: pointer;
  padding: 0;
  width: 30px;
  height: 30px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  transition: all 0.2s;
}
.modal-close:hover {
  background: #e2e6ec;
  color: #1a202c;
}

.snapshot-modal .modal-body {
  padding: 20px;
  overflow-y: auto;
  flex: 1;
}

.snapshot-modal .loading,
.snapshot-modal .empty {
  text-align: center;
  color: #8896ab;
  padding: 40px 20px;
}

.snapshot-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.snapshot-item {
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 6px;
  padding: 12px;
  cursor: pointer;
  transition: all 0.2s;
}
.snapshot-item:hover {
  border-color: #4f9cf9;
  background: #f9fafb;
}
.snapshot-item.selected {
  border-color: #4f9cf9;
  background: #e8f0fe;
  box-shadow: 0 0 0 2px rgba(79, 156, 249, 0.2);
}

.snapshot-name {
  font-size: 14px;
  font-weight: 500;
  color: #374151;
  margin-bottom: 4px;
}

.snapshot-time {
  font-size: 11px;
  color: #8896ab;
  margin-bottom: 8px;
}

.snapshot-info,
.snapshot-stats {
  font-size: 11px;
  color: #5a6577;
  line-height: 1.6;
}

.snapshot-modal .modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding: 16px 20px;
  border-top: 1px solid #e2e6ec;
}

/* 评分维度配置 */
.btn-dim-config {
  background: transparent;
  border: 1px solid #e2e6ec;
  border-radius: 3px;
  color: #5a6577;
  font-size: 11px;
  padding: 4px 8px;
  cursor: pointer;
  transition: all 0.2s;
  white-space: nowrap;
}
.btn-dim-config:hover {
  border-color: #4f9cf9;
  color: #4f9cf9;
  background: rgba(79, 156, 249, 0.05);
}
.dim-count {
  font-size: 10px;
  color: #8896ab;
}

/* 主题描述/热启动弹窗 */
.text-modal {
  max-width: 520px;
}
.text-modal .modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 20px;
  border-bottom: 1px solid #e2e6ec;
}
.text-modal .modal-header h3 {
  margin: 0;
  color: #374151;
  font-size: 15px;
}
.text-modal .modal-body {
  padding: 16px 20px;
}
.modal-hint {
  font-size: 11px;
  color: #5a6577;
  margin: 0 0 10px 0;
  line-height: 1.5;
}
.modal-textarea {
  width: 100%;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  padding: 10px 12px;
  color: #1a202c;
  font-size: 13px;
  outline: none;
  resize: vertical;
  min-height: 100px;
  line-height: 1.6;
  font-family: inherit;
  transition: border-color 0.2s;
  box-sizing: border-box;
}
.modal-textarea:focus {
  border-color: #4f9cf9;
}
.modal-textarea::placeholder {
  color: #8896ab;
}
.text-modal .modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 12px 20px;
  border-top: 1px solid #e2e6ec;
}
</style>
