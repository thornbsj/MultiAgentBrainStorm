<template>
  <div v-if="visible" class="review-overlay" @click.self="() => {}">
    <div class="review-dialog">
      <h3 class="review-title">发散轮论点审查</h3>
      <p class="review-hint">请审查以下论点，可编辑标题、删除或调整顺序，确认后将进入标准讨论轮</p>

      <div class="topics-list">
        <div
          v-for="(topic, index) in editableTopics"
          :key="topic.id"
          class="topic-item"
          :class="{ 'topic-item--dragging': dragIndex === index }"
          draggable="true"
          @dragstart="onDragStart(index, $event)"
          @dragover.prevent="onDragOver(index)"
          @dragend="onDragEnd"
        >
          <span class="topic-index">{{ index + 1 }}</span>

          <div class="topic-content">
            <template v-if="editingIndex === index">
              <input
                ref="editInput"
                v-model="editableTopics[index].label"
                class="topic-edit-input"
                @blur="editingIndex = -1"
                @keydown.enter="editingIndex = -1"
                @keydown.esc="editingIndex = -1"
              />
            </template>
            <template v-else>
              <span class="topic-label" @click="startEdit(index)">{{ topic.label }}</span>
            </template>
            <span v-if="topic.description" class="topic-desc">{{ topic.description }}</span>
            <span v-if="topic.source_agents && topic.source_agents.length" class="topic-agents">
              来源：{{ topic.source_agents.join(', ') }}
            </span>
          </div>

          <div class="topic-actions">
            <button
              class="action-btn"
              :disabled="index === 0"
              title="上移"
              @click="moveUp(index)"
            >↑</button>
            <button
              class="action-btn"
              :disabled="index === editableTopics.length - 1"
              title="下移"
              @click="moveDown(index)"
            >↓</button>
            <button
              class="action-btn action-btn--delete"
              title="删除"
              @click="removeTopic(index)"
            >✕</button>
          </div>
        </div>

        <div v-if="editableTopics.length === 0" class="topics-empty">
          暂无论点
        </div>
      </div>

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
import { ref, watch, nextTick } from 'vue'
import { useSessionStore } from '../stores/session.js'
import { sessionApi } from '../api/index.js'

const props = defineProps({
  visible: Boolean,
  topics: {
    type: Array,
    default: () => []
  }
})

const emit = defineEmits(['confirmed'])

const sessionStore = useSessionStore()
const editableTopics = ref([])
const editingIndex = ref(-1)
const loading = ref(false)
const dragIndex = ref(-1)
const editInput = ref(null)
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

function startEdit(index) {
  editingIndex.value = index
  nextTick(() => {
    const inputs = editInput.value
    if (inputs) {
      const el = Array.isArray(inputs) ? inputs[0] : inputs
      el && el.focus()
    }
  })
}

function moveUp(index) {
  if (index <= 0) return
  const arr = editableTopics.value
  ;[arr[index - 1], arr[index]] = [arr[index], arr[index - 1]]
}

function moveDown(index) {
  const arr = editableTopics.value
  if (index >= arr.length - 1) return
  ;[arr[index], arr[index + 1]] = [arr[index + 1], arr[index]]
}

function removeTopic(index) {
  editableTopics.value.splice(index, 1)
}

// 拖拽排序
function onDragStart(index, event) {
  dragIndex.value = index
  event.dataTransfer.effectAllowed = 'move'
}

function onDragOver(index) {
  if (dragIndex.value === -1 || dragIndex.value === index) return
  const arr = editableTopics.value
  const dragged = arr.splice(dragIndex.value, 1)[0]
  arr.splice(index, 0, dragged)
  dragIndex.value = index
}

function onDragEnd() {
  dragIndex.value = -1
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
  loading.value = true
  try {
    await sessionApi.confirmTopics(sessionStore.sessionId, editableTopics.value, convGuidance.value)
    emit('confirmed')
  } catch (e) {
    console.error('Confirm topics failed:', e)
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

.topics-list {
  flex: 1;
  overflow-y: auto;
  padding: 0 24px;
  margin-bottom: 16px;
  max-height: 50vh;
}

.topic-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid transparent;
  margin-bottom: 6px;
  background: #edf0f4;
  cursor: grab;
  transition: all 0.15s;
}
.topic-item:hover {
  background: #e5e7eb;
  border-color: #e2e6ec;
}
.topic-item--dragging {
  opacity: 0.5;
  border-color: #4f9cf9;
}

.topic-index {
  flex-shrink: 0;
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #e2e6ec;
  border-radius: 50%;
  font-size: 12px;
  font-weight: 600;
  color: #5a6577;
  margin-top: 2px;
}

.topic-content {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.topic-label {
  font-size: 14px;
  color: #1a202c;
  cursor: text;
  padding: 2px 4px;
  border-radius: 4px;
  transition: background 0.15s;
  word-break: break-word;
}
.topic-label:hover {
  background: #dde1e8;
}

.topic-edit-input {
  width: 100%;
  background: #ffffff;
  border: 1px solid #4f9cf9;
  border-radius: 4px;
  padding: 4px 8px;
  color: #1a202c;
  font-size: 14px;
  outline: none;
}

.topic-desc {
  font-size: 12px;
  color: #8896ab;
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.topic-agents {
  font-size: 11px;
  color: #c9cdd6;
}

.topic-actions {
  display: flex;
  gap: 4px;
  flex-shrink: 0;
  margin-top: 2px;
}

.action-btn {
  width: 26px;
  height: 26px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  color: #8896ab;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.15s;
}
.action-btn:hover:not(:disabled) {
  background: #dde1e8;
  color: #1a202c;
  border-color: #c9cdd6;
}
.action-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}
.action-btn--delete:hover:not(:disabled) {
  background: rgba(255, 77, 79, 0.15);
  color: #ff4d4f;
  border-color: rgba(255, 77, 79, 0.3);
}

.topics-empty {
  text-align: center;
  color: #c9cdd6;
  font-size: 14px;
  padding: 32px 0;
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
