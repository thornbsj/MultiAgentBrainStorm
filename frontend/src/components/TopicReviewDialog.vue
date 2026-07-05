<template>
  <div v-if="visible" class="review-overlay" @click.self="() => {}">
    <div class="review-dialog">
      <h3 class="review-title">发散轮论点审查</h3>
      <p class="review-hint">请审查以下论点，可编辑标题、删除或调整顺序，确认后将进入标准讨论轮</p>

      <TopicList v-model="editableTopics" />

      <div class="guidance-section">
        <label class="guidance-label" for="conv-guidance">
          标准轮指导性描述 <span class="guidance-optional">（可选）</span>
        </label>
        <input
          id="conv-guidance"
          v-model="convGuidance"
          type="text"
          class="guidance-input"
          placeholder="例如：重点关注技术可行性和用户价值的平衡"
          maxlength="200"
        />
      </div>

      <div class="review-actions">
        <span v-if="editableTopics.length > 0" class="topic-count">
          共 {{ editableTopics.length }} 个论点
        </span>
        <button
          class="btn btn-primary btn-confirm"
          :disabled="loading || editableTopics.length === 0"
          @click="handleConfirm"
        >
          <span v-if="loading" class="loading-spinner"></span>
          {{ loading ? '提交中...' : '确认进入标准轮' }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import { useSessionStore } from '../stores/session.js'
import { useAgentsStore } from '../stores/agents.js'
import { sessionApi } from '../api/index.js'
import { createLogger } from '../utils/logger.js'
import TopicList from './TopicList.vue'

const logger = createLogger('TopicReview')

const props = defineProps({
  visible: Boolean,
  topics: {
    type: Array,
    default: () => []
  }
})

const emit = defineEmits(['confirmed'])

const sessionStore = useSessionStore()
const agentsStore = useAgentsStore()
const editableTopics = ref([])
const loading = ref(false)
const convGuidance = ref('')

// 当对话框打开时，重置指导语和论点列表
watch(
  () => props.visible,
  (val) => {
    if (val) {
      convGuidance.value = ''
    }
  }
)

// 当 topics prop 变化时，深拷贝一份用于编辑
watch(
  () => props.topics,
  (val) => {
    editableTopics.value = (val || []).map(t => ({ ...t }))
  },
  { immediate: true, deep: true }
)

/**
 * 校验标准轮 Agent 的 eval_dimension_keys 是否与当前评价维度匹配
 */
function validateAgentDimensions() {
  const result = { ok: true, warnings: [], errors: [] }
  const evalDims = sessionStore.sessionConfig?.eval_dimensions || []
  const currentDimKeys = new Set(evalDims.map(d => d.key))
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

async function handleConfirm() {
  if (loading.value || editableTopics.value.length === 0) return
  if (!sessionStore.sessionId) {
    sessionStore.addBubble({
      type: 'error',
      content: '没有活跃的会话，无法提交论点',
      timestamp: new Date().toISOString()
    })
    return
  }

  // 校验标准轮 Agent 的维度配置
  const validation = validateAgentDimensions()
  if (!validation.ok) {
    alert('标准轮 Agent 维度配置错误：\n\n' + validation.errors.join('\n'))
    return
  }
  if (validation.warnings.length > 0) {
    const proceed = confirm('标准轮 Agent 维度配置警告：\n\n' + validation.warnings.join('\n') + '\n\n是否继续？')
    if (!proceed) return
  }

  loading.value = true
  try {
    await sessionApi.confirmTopics(sessionStore.sessionId, editableTopics.value, convGuidance.value)
    emit('confirmed')
  } catch (e) {
    logger.error('Confirm topics failed:', e)
    const status = e?.response?.status
    const detail = e?.response?.data?.detail || ''
    if (status === 400 && detail.includes('没有等待确认')) {
      sessionStore.addBubble({
        type: 'error',
        content: '会话已不再等待论点确认，请刷新页面查看最新状态',
        timestamp: new Date().toISOString()
      })
      emit('confirmed')
    } else {
      sessionStore.addBubble({
        type: 'error',
        content: `提交论点失败：${e.message || '未知错误'}`,
        timestamp: new Date().toISOString()
      })
    }
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.review-overlay {
  position: fixed;
  inset: 0;
  z-index: 1000;
  background: rgba(0, 0, 0, 0.35);
  display: flex;
  align-items: center;
  justify-content: center;
  backdrop-filter: blur(4px);
}

.review-dialog {
  background: #f0f2f5;
  border: 1px solid #e2e6ec;
  border-radius: 12px;
  width: 620px;
  max-width: 90vw;
  max-height: 80vh;
  display: flex;
  flex-direction: column;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.15);
}

.review-title {
  font-size: 18px;
  font-weight: 600;
  color: #111827;
  padding: 20px 24px 0;
}

.review-hint {
  font-size: 13px;
  color: #8896ab;
  padding: 8px 24px 16px;
  line-height: 1.5;
}

.guidance-section {
  padding: 0 24px 12px;
  border-top: 1px solid #e2e6ec;
  padding-top: 12px;
}

.guidance-label {
  display: block;
  font-size: 13px;
  color: #5a6577;
  margin-bottom: 6px;
}

.guidance-optional {
  font-size: 12px;
  color: #8896ab;
}

.guidance-input {
  width: 100%;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 6px;
  padding: 8px 12px;
  color: #1a202c;
  font-size: 13px;
  outline: none;
  transition: border-color 0.15s;
  box-sizing: border-box;
}
.guidance-input:focus {
  border-color: #4f9cf9;
}
.guidance-input::placeholder {
  color: #c9cdd6;
}

.review-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 16px;
  padding: 16px 24px;
  border-top: 1px solid #e2e6ec;
}

.topic-count {
  font-size: 12px;
  color: #8896ab;
}

.btn-confirm {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 24px;
  font-size: 14px;
}

.loading-spinner {
  width: 14px;
  height: 14px;
  border: 2px solid rgba(255, 255, 255, 0.3);
  border-top-color: white;
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}
</style>
