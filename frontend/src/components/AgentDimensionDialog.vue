<template>
  <div v-if="visible" class="dim-overlay" @click.self="handleClose">
    <div class="dim-dialog">
      <div class="dialog-header">
        <h3>评分维度分配 — {{ agent?.name || '' }}</h3>
        <button class="modal-close" @click="handleClose">×</button>
      </div>
      <div class="dialog-body">
        <p class="hint">
          勾选该 Agent 在标准轮中负责评分的维度。不勾选任何维度时，Agent 将负责全部维度。
        </p>

        <div v-if="loading" class="loading">加载中...</div>
        <div v-else-if="effectiveDimensions.length === 0" class="empty">当前无可用评分维度</div>
        <div v-else class="dimension-list">
          <label
            v-for="dim in effectiveDimensions"
            :key="dim.key"
            class="dim-item"
            :class="{ checked: selectedKeys.includes(dim.key) }"
          >
            <input
              type="checkbox"
              :value="dim.key"
              v-model="selectedKeys"
            />
            <div class="dim-info">
              <span class="dim-label">{{ dim.label }}</span>
              <span class="dim-key">{{ dim.key }}</span>
              <span class="dim-desc">{{ dim.description }}</span>
            </div>
          </label>
        </div>

        <div class="selection-summary">
          <span v-if="selectedKeys.length === 0" class="summary-all">全部维度（未指定）</span>
          <span v-else class="summary-count">已选 {{ selectedKeys.length }} / {{ effectiveDimensions.length }} 个维度</span>
        </div>
      </div>
      <div class="dialog-footer">
        <button class="btn btn-ghost" @click="handleClose">取消</button>
        <button class="btn btn-primary" @click="handleSave" :disabled="saving">
          {{ saving ? '保存中...' : '保存' }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useAgentsStore } from '../stores/agents.js'
import { dimensionApi } from '../api/index.js'
import { createLogger } from '../utils/logger.js'

const logger = createLogger('AgentDimension')

const props = defineProps({
  visible: { type: Boolean, default: false },
  agent: { type: Object, default: null },
  // 全量评价维度列表（从 eval_dimensions.json 加载，作为 API 失败时的 fallback）
  allDimensions: { type: Array, default: () => [] },
  // 'div' 或 'conv'
  phase: { type: String, default: 'conv' }
})

const emit = defineEmits(['close', 'saved'])

const agentsStore = useAgentsStore()
const selectedKeys = ref([])
const loading = ref(false)
const saving = ref(false)
// 本地维度缓存：每次对话框打开时从后端刷新，避免父组件缓存陈旧
const localDimensions = ref([])
// 优先使用本地拉取的最新维度，失败时回退到父组件传入的 allDimensions
const effectiveDimensions = computed(() =>
  localDimensions.value.length > 0 ? localDimensions.value : props.allDimensions
)

async function reloadDimensions() {
  loading.value = true
  try {
    const resp = await dimensionApi.get()
    const dims = resp?.data?.dimensions || []
    if (Array.isArray(dims)) localDimensions.value = dims
  } catch (e) {
    logger.warn('reloadDimensions failed, fallback to props.allDimensions:', e)
    // 保留旧缓存（不清空），父组件 allDimensions 作兜底
  } finally {
    loading.value = false
  }
}

// 对话框打开时：刷新维度列表 + 初始化勾选状态
watch(
  () => [props.visible, props.agent],
  async ([isVisible, agent]) => {
    if (!isVisible) return
    await reloadDimensions()
    if (agent) {
      const keys = agent.eval_dimension_keys || []
      selectedKeys.value = [...keys]
    }
  },
  { immediate: true }
)

async function handleSave() {
  if (!props.agent) return
  saving.value = true
  try {
    const ok = await agentsStore.updateAgentDimensions(
      props.agent.id,
      props.phase,
      selectedKeys.value
    )
    if (ok) {
      emit('saved')
      handleClose()
    } else {
      alert('保存失败，请重试')
    }
  } catch (e) {
    logger.error('Save dimensions failed:', e)
    alert('保存失败: ' + (e.message || e))
  } finally {
    saving.value = false
  }
}

function handleClose() {
  emit('close')
}
</script>

<style scoped>
.dim-overlay {
  position: fixed;
  inset: 0;
  z-index: 1000;
  background: rgba(0, 0, 0, 0.35);
  display: flex;
  align-items: center;
  justify-content: center;
  backdrop-filter: blur(4px);
}

.dim-dialog {
  background: #f0f2f5;
  border: 1px solid #e2e6ec;
  border-radius: 12px;
  width: 480px;
  max-width: 90vw;
  max-height: 80vh;
  display: flex;
  flex-direction: column;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.15);
}

.dialog-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 20px;
  border-bottom: 1px solid #e2e6ec;
}

.dialog-header h3 {
  margin: 0;
  color: #374151;
  font-size: 15px;
}

.modal-close {
  background: none;
  border: none;
  color: #8896ab;
  font-size: 22px;
  cursor: pointer;
  padding: 0;
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  transition: all 0.2s;
}
.modal-close:hover {
  background: #e2e6ec;
  color: #374151;
}

.dialog-body {
  padding: 16px 20px;
  overflow-y: auto;
  flex: 1;
}

.hint {
  font-size: 12px;
  color: #8896ab;
  margin: 0 0 12px;
}

.loading, .empty {
  text-align: center;
  color: #8896ab;
  padding: 30px;
  font-size: 13px;
}

.dimension-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.dim-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 6px;
  padding: 10px 12px;
  cursor: pointer;
  transition: all 0.15s;
}
.dim-item:hover {
  border-color: #4f9cf9;
}
.dim-item.checked {
  border-color: #4f9cf9;
  background: #f0f7ff;
}

.dim-item input[type="checkbox"] {
  margin-top: 2px;
  width: 16px;
  height: 16px;
  accent-color: #4f9cf9;
  cursor: pointer;
  flex-shrink: 0;
}

.dim-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.dim-label {
  font-size: 13px;
  font-weight: 600;
  color: #1a202c;
}

.dim-key {
  font-size: 11px;
  color: #8896ab;
  font-family: monospace;
}

.dim-desc {
  font-size: 11px;
  color: #5a6577;
  line-height: 1.4;
}

.selection-summary {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid #e2e6ec;
}
.summary-all {
  font-size: 12px;
  color: #8896ab;
  font-style: italic;
}
.summary-count {
  font-size: 12px;
  color: #4f9cf9;
  font-weight: 500;
}

.dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 14px 20px;
  border-top: 1px solid #e2e6ec;
}
</style>
