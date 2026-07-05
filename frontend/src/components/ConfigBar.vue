<template>
  <!-- 配置区 -->
  <div class="config-area">
    <label class="config-item">
      <span>发散轮最大轮次</span>
      <input
        type="number"
        :value="modelValue.max_div_rounds"
        @input="patchModel({ max_div_rounds: toNum($event.target.value, 3) })"
        min="1" max="10"
        :disabled="isRunning || isPaused"
      />
    </label>
    <label class="config-item">
      <span>最大论点数</span>
      <input
        type="number"
        :value="modelValue.max_raw_ideas"
        @input="patchModel({ max_raw_ideas: toNum($event.target.value, 15) })"
        min="5" max="999"
        :disabled="isRunning || isPaused"
      />
    </label>
    <!-- 通用参数 + 策略观点数量：统一收到"设置"浮层里 -->
    <SettingsPopover
      :modelValue="modelValue"
      @update:modelValue="(v) => emit('update:modelValue', v)"
      :is-running="isRunning"
      :is-paused="isPaused"
      :debug-waiting-step="!!debugStore.waitingStep"
    />
    <label class="config-item debug-toggle">
      <span>自动模式</span>
      <input
        type="checkbox"
        :checked="autoMode"
        @change="autoMode = $event.target.checked"
        :disabled="(isRunning || isPaused) && !debugStore.waitingStep"
      />
    </label>
    <label class="config-item debug-toggle">
      <span>Baseline模式</span>
      <input
        type="checkbox"
        :checked="modelValue.baseline_mode"
        @change="patchModel({ baseline_mode: $event.target.checked })"
        :disabled="isRunning || isPaused"
        title="使用单个Agent作为基线对照"
      />
    </label>
    <label class="config-item traversal-order">
      <span>遍历顺序</span>
      <div class="traversal-radio-group">
        <label class="radio-inline">
          <input
            type="radio"
            value="bottom_up"
            :checked="modelValue.eval_traversal_order === 'bottom_up'"
            @change="patchModel({ eval_traversal_order: 'bottom_up' })"
            :disabled="isRunning || isPaused"
            title="从下往上"
          />
          <span>从下往上</span>
        </label>
        <label class="radio-inline">
          <input
            type="radio"
            value="top_down"
            :checked="modelValue.eval_traversal_order === 'top_down'"
            @change="patchModel({ eval_traversal_order: 'top_down' })"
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
      <span class="dim-count">{{ modelValue.eval_dimensions.length }}项</span>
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

  <!-- 评分维度持久化配置对话框 -->
  <DimensionConfigDialog
    :visible="showDimensionConfigDialog"
    :topic="topic"
    @close="showDimensionConfigDialog = false"
    @saved="handleDimensionSaved"
  />
</template>

<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import { useSessionStore } from '../stores/session.js'
import { useDebugStore } from '../stores/debug.js'
import { dimensionApi } from '../api/index.js'
import { createLogger } from '../utils/logger.js'
import DimensionConfigDialog from './DimensionConfigDialog.vue'
import SettingsPopover from './SettingsPopover.vue'

const logger = createLogger('ConfigBar')

const sessionStore = useSessionStore()
const debugStore = useDebugStore()

const props = defineProps({
  modelValue: {
    type: Object,
    required: true
  },
  topic: {
    type: String,
    default: ''
  }
})

const emit = defineEmits(['update:modelValue', 'dimension-saved'])

function patchModel(patch) {
  emit('update:modelValue', { ...props.modelValue, ...patch })
}

// 把 input[type=number] 的字符串值解析为数值；空串/非法值时回落到 fallback
function toNum(raw, fallback) {
  if (raw === '' || raw === null || raw === undefined) return fallback
  const n = Number(raw)
  return Number.isFinite(n) ? n : fallback
}

// ── Dimension config dialog state ──
const showDimensionConfigDialog = ref(false)

// ── Config persistence ──
const CONFIG_STORAGE_KEY = 'aibrainstorm_user_config'

function loadPersistedConfig() {
  try {
    const raw = localStorage.getItem(CONFIG_STORAGE_KEY)
    if (raw) {
      const saved = JSON.parse(raw)
      logger.debug('Loaded persisted config from localStorage:', saved)
      return saved
    }
  } catch (e) {
    logger.warn('Failed to load persisted config:', e)
  }
  return null
}

function persistConfig(cfg) {
  try {
    // 不持久化 eval_dimensions（复杂对象，由后端独立管理）
    const { eval_dimensions, ...rest } = cfg
    localStorage.setItem(CONFIG_STORAGE_KEY, JSON.stringify(rest))
  } catch (e) {
    logger.warn('Failed to persist config:', e)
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
  eval_dimensions: [],
  baseline_mode: false,
  diverge_max_original: 2,
  diverge_max_derivative: 1,
  deep_cultivate_max_derivative: 2,
  deep_cultivate_max_original: 1,
}

// Initialize config from defaults + persisted, merged into parent's modelValue
const initialConfig = { ...defaults, ...persisted }
Object.keys(initialConfig).forEach(key => {
  if (props.modelValue[key] === undefined) {
    props.modelValue[key] = initialConfig[key]
  }
})

// 当用户修改配置时，自动持久化到 localStorage
watch(
  () => ({ ...props.modelValue }),
  (cfg) => {
    persistConfig(cfg)
  },
  { deep: true }
)

// ── Computed ──
const isRunning = computed(() => sessionStore.status === 'running')
const isPaused = computed(() => sessionStore.status === 'paused')

// 自动模式 = !debug_mode（反向绑定）
const autoMode = computed({
  get: () => !props.modelValue.debug_mode,
  set: (val) => { patchModel({ debug_mode: !val }) }
})

const phaseLabels = {
  idle: '就绪',
  divergence: '发散轮',
  convergence: '标准轮',
  done: '已完成'
}

const phaseLabel = computed(() => phaseLabels[sessionStore.phase] || '就绪')
const phaseClass = computed(() => `phase-${sessionStore.phase || 'idle'}`)

function formatNumber(num) {
  if (num >= 1000) {
    return (num / 1000).toFixed(1) + 'K'
  }
  return num.toString()
}

async function handleDimensionSaved() {
  try {
    const resp = await dimensionApi.get()
    const dimensions = resp.data.dimensions || []
    props.modelValue.eval_dimensions = dimensions
    sessionStore.setSessionConfig({ eval_dimensions: dimensions })
  } catch (e) {
    logger.error('加载维度配置失败:', e)
  }
}

// ── Lifecycle ──
onMounted(async () => {
  try {
    const resp = await dimensionApi.get()
    const dimensions = resp.data.dimensions || []
    if (dimensions.length > 0) {
      props.modelValue.eval_dimensions = dimensions
    }
  } catch (e) {
    logger.error('加载持久化维度配置失败:', e)
  }
})

// ── Watchers: agent-IDs sync ──
// 当 Agent 列表加载后，同步到 config（用于提交给后端）
watch(
  () => sessionStore.sessionConfig?.agent_ids_div,
  (ids) => {
    if (ids && ids.length > 0) {
      props.modelValue.agent_ids_div = ids
    }
  }
)

watch(
  () => sessionStore.sessionConfig?.agent_ids_conv,
  (ids) => {
    if (ids && ids.length > 0) {
      props.modelValue.agent_ids_conv = ids
    }
  }
)

// ── Watcher: sessionConfig sync ──
// 当 sessionStore 中的配置参数变化时，同步到 config
// 这样在后端返回会话状态时，前端配置可以自动更新
// 注意：在 reset() 期间需要暂停同步，避免默认值覆盖用户设置
let skipConfigSync = false

watch(
  () => sessionStore.sessionConfig,
  (sessionCfg) => {
    if (skipConfigSync) return
    if (!sessionCfg) return
    // 无活跃会话时不同步，避免 immediate: true 在组件挂载时
    // 用 sessionConfig 默认值覆盖 localStorage 中用户持久化的配置
    if (!sessionStore.sessionId && sessionStore.status === 'idle') return
    // 同步所有配置参数（不包括 agent_ids，上面已有专门的 watch）
    if (sessionCfg.max_div_rounds !== undefined) {
      props.modelValue.max_div_rounds = sessionCfg.max_div_rounds
    }
    if (sessionCfg.max_raw_ideas !== undefined) {
      props.modelValue.max_raw_ideas = sessionCfg.max_raw_ideas
    }
    if (sessionCfg.working_memory_window !== undefined) {
      props.modelValue.working_memory_window = sessionCfg.working_memory_window
    }
    if (sessionCfg.conclusion_similarity_threshold !== undefined) {
      props.modelValue.conclusion_similarity_threshold = sessionCfg.conclusion_similarity_threshold
    }
    if (sessionCfg.debug_mode !== undefined) {
      props.modelValue.debug_mode = sessionCfg.debug_mode
    }
    if (sessionCfg.eval_traversal_order !== undefined) {
      props.modelValue.eval_traversal_order = sessionCfg.eval_traversal_order
    }
    if (sessionCfg.conv_guidance !== undefined) {
      props.modelValue.conv_guidance = sessionCfg.conv_guidance
    }
    if (sessionCfg.eval_dimensions && sessionCfg.eval_dimensions.length > 0) {
      props.modelValue.eval_dimensions = sessionCfg.eval_dimensions
    }
    if (sessionCfg.baseline_mode !== undefined) {
      props.modelValue.baseline_mode = sessionCfg.baseline_mode
    }
    // 同步观点数量配置
    if (sessionCfg.diverge_max_original !== undefined) {
      props.modelValue.diverge_max_original = sessionCfg.diverge_max_original
    }
    if (sessionCfg.diverge_max_derivative !== undefined) {
      props.modelValue.diverge_max_derivative = sessionCfg.diverge_max_derivative
    }
    if (sessionCfg.deep_cultivate_max_derivative !== undefined) {
      props.modelValue.deep_cultivate_max_derivative = sessionCfg.deep_cultivate_max_derivative
    }
    if (sessionCfg.deep_cultivate_max_original !== undefined) {
      props.modelValue.deep_cultivate_max_original = sessionCfg.deep_cultivate_max_original
    }
  },
  { deep: true, immediate: true }
)

defineExpose({
  skipConfigSyncStart: () => { skipConfigSync = true },
  skipConfigSyncEnd: () => { skipConfigSync = false },
  showDimensionConfigDialog,
  openDimensionConfig: () => { showDimensionConfigDialog.value = true },
  defaults
})
</script>

<style scoped>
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
</style>
