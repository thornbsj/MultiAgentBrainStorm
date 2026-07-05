<template>
  <div v-if="visible" class="dimension-overlay" @click.self="handleClose">
    <div class="dimension-dialog">
      <div class="dialog-header">
        <h3>默认评分维度配置（持久化）</h3>
        <button class="modal-close" @click="handleClose">×</button>
      </div>
      <div class="dialog-body">
        <p class="hint">此配置将持久化保存，作为新会话的默认维度</p>

        <div v-if="loading" class="loading">加载中...</div>
        <div v-else-if="editable.length === 0" class="empty">暂无维度，请添加</div>
        <div v-else class="dimension-list">
          <div v-for="(dim, i) in editable" :key="dim.key + i" class="dimension-item">
            <span class="dim-index">{{ i + 1 }}</span>
            <div class="dim-fields">
              <input v-model="dim.key" class="dim-key" placeholder="key" />
              <input v-model="dim.label" class="dim-label" placeholder="标签" />
              <input v-model="dim.description" class="dim-desc" placeholder="1-5分说明" />
              <input type="number" v-model.number="dim.threshold" class="dim-threshold" min="1" max="5" step="0.5" />
            </div>
            <button class="dim-remove" @click="removeDimension(i)" :disabled="editable.length <= 1" title="删除">×</button>
          </div>
        </div>

        <div class="dialog-actions">
          <button class="btn-add" @click="addDimension" :disabled="loading">+ 添加维度</button>
          <button class="btn-reset" @click="handleReset" :disabled="loading">重置为默认</button>
          <button
            class="btn-auto-gen"
            :disabled="loading || genLoading || !topic.trim()"
            @click="handleAutoGenerate"
            :title="!topic.trim() ? '需要先输入主题才能自动生成' : '根据主题自动生成评分维度'"
          >
            <span v-if="genLoading" class="spinner"></span>
            {{ genLoading ? '生成中...' : '自动生成' }}
          </button>
        </div>
      </div>
      <div class="dialog-footer">
        <button class="btn btn-ghost" @click="handleClose">取消</button>
        <button class="btn btn-primary" @click="handleSave" :disabled="loading || editable.length === 0">保存</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import { dimensionApi } from '../api/index.js'
import { useSessionStore } from '../stores/session.js'
import { createLogger } from '../utils/logger.js'

const logger = createLogger('DimensionConfig')

const props = defineProps({
  visible: { type: Boolean, default: false },
  topic: { type: String, default: '' }
})

const emit = defineEmits(['close', 'saved'])

const sessionStore = useSessionStore()
const editable = ref([])
const loading = ref(false)
const genLoading = ref(false)

// 当对话框打开时，从后端加载持久化维度
watch(() => props.visible, async (newVal) => {
  if (newVal) {
    await loadDimensions()
  }
})

async function loadDimensions() {
  loading.value = true
  try {
    const resp = await dimensionApi.get()
    editable.value = (resp.data.dimensions || []).map(d => ({ ...d }))
  } catch (e) {
    logger.error('加载维度配置失败:', e)
    sessionStore.addBubble({
      type: 'error',
      content: `加载维度配置失败：${e.message || '未知错误'}`,
      timestamp: new Date().toISOString()
    })
  } finally {
    loading.value = false
  }
}

function addDimension() {
  editable.value.push({
    key: '',
    label: '',
    description: '',
    threshold: 2.0,
  })
}

function removeDimension(index) {
  editable.value.splice(index, 1)
}

async function handleSave() {
  // 有效性检查
  for (const dim of editable.value) {
    if (!dim.key.trim() || !dim.label.trim()) {
      sessionStore.addBubble({
        type: 'error',
        content: '每个维度的 key 和标签不能为空',
        timestamp: new Date().toISOString()
      })
      return
    }
  }

  loading.value = true
  try {
    await dimensionApi.save(editable.value)
    emit('saved')
    sessionStore.addBubble({
      type: 'system',
      content: `已保存 ${editable.value.length} 个评分维度（持久化）`,
      timestamp: new Date().toISOString()
    })
    handleClose()
  } catch (e) {
    logger.error('保存维度配置失败:', e)
    sessionStore.addBubble({
      type: 'error',
      content: `保存维度配置失败：${e.message || '未知错误'}`,
      timestamp: new Date().toISOString()
    })
  } finally {
    loading.value = false
  }
}

async function handleReset() {
  if (!confirm('确认重置为硬编码默认维度？当前配置将被覆盖。')) return
  loading.value = true
  try {
    const resp = await dimensionApi.reset()
    editable.value = (resp.data.dimensions || []).map(d => ({ ...d }))
    sessionStore.addBubble({
      type: 'system',
      content: '已重置为默认评分维度',
      timestamp: new Date().toISOString()
    })
  } catch (e) {
    logger.error('重置维度配置失败:', e)
    sessionStore.addBubble({
      type: 'error',
      content: `重置维度配置失败：${e.message || '未知错误'}`,
      timestamp: new Date().toISOString()
    })
  } finally {
    loading.value = false
  }
}

async function handleAutoGenerate() {
  if (!props.topic.trim()) return
  if (editable.value.length > 0) {
    if (!confirm('自动生成将替换当前所有维度，是否继续？')) return
  }
  genLoading.value = true
  try {
    const resp = await dimensionApi.generate(props.topic)
    const dims = resp.data.dimensions || []
    editable.value = dims.map(d => ({ ...d }))
    sessionStore.addBubble({
      type: 'system',
      content: `已自动生成 ${dims.length} 个评分维度，请确认后保存`,
      timestamp: new Date().toISOString()
    })
  } catch (e) {
    const detail = e.response?.data?.detail || e.message || '生成失败'
    sessionStore.addBubble({
      type: 'error',
      content: `自动生成评分维度失败：${detail}`,
      timestamp: new Date().toISOString()
    })
  } finally {
    genLoading.value = false
  }
}

function handleClose() {
  emit('close')
}
</script>

<style scoped>
.dimension-overlay {
  position: fixed;
  inset: 0;
  z-index: 1010;
  background: rgba(0, 0, 0, 0.35);
  display: flex;
  align-items: center;
  justify-content: center;
  backdrop-filter: blur(4px);
}

.dimension-dialog {
  background: #f0f2f5;
  border: 1px solid #e2e6ec;
  border-radius: 12px;
  width: 700px;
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
  gap: 8px;
}

.dimension-item {
  display: flex;
  align-items: center;
  gap: 8px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 6px;
  padding: 8px 12px;
}

.dim-index {
  font-size: 12px;
  color: #8896ab;
  min-width: 18px;
  text-align: center;
}

.dim-fields {
  flex: 1;
  display: flex;
  gap: 6px;
  align-items: center;
}

.dim-fields .dim-key {
  width: 90px;
  background: #f7f8fa;
  border: 1px solid #e2e6ec;
  border-radius: 3px;
  padding: 4px 8px;
  color: #1a202c;
  font-size: 12px;
  font-family: monospace;
  outline: none;
}

.dim-fields .dim-label {
  width: 70px;
  background: #f7f8fa;
  border: 1px solid #e2e6ec;
  border-radius: 3px;
  padding: 4px 8px;
  color: #1a202c;
  font-size: 12px;
  outline: none;
}

.dim-fields .dim-desc {
  flex: 1;
  background: #f7f8fa;
  border: 1px solid #e2e6ec;
  border-radius: 3px;
  padding: 4px 8px;
  color: #374151;
  font-size: 11px;
  outline: none;
}

.dim-fields .dim-threshold {
  width: 50px;
  background: #f7f8fa;
  border: 1px solid #e2e6ec;
  border-radius: 3px;
  padding: 4px 8px;
  color: #1a202c;
  font-size: 12px;
  outline: none;
  text-align: center;
}

.dim-fields input:focus {
  border-color: #4f9cf9;
}

.dim-remove {
  width: 24px;
  height: 24px;
  border: 1px solid #fca5a5;
  border-radius: 4px;
  background: #fef2f2;
  color: #dc2626;
  font-size: 15px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  flex-shrink: 0;
}
.dim-remove:hover:not(:disabled) {
  background: #fee2e2;
  border-color: #f87171;
}
.dim-remove:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.dialog-actions {
  display: flex;
  gap: 10px;
  margin-top: 12px;
}

.btn-add {
  background: transparent;
  border: 1px dashed #e2e6ec;
  border-radius: 4px;
  color: #4f9cf9;
  font-size: 12px;
  padding: 6px 14px;
  cursor: pointer;
}
.btn-add:hover:not(:disabled) {
  border-color: #4f9cf9;
  background: rgba(79, 156, 249, 0.05);
}
.btn-add:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.btn-reset {
  background: transparent;
  border: 1px solid #fca5a5;
  border-radius: 4px;
  color: #dc2626;
  font-size: 12px;
  padding: 6px 14px;
  cursor: pointer;
}
.btn-reset:hover:not(:disabled) {
  background: #fee2e2;
  border-color: #f87171;
}
.btn-reset:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.btn-auto-gen {
  background: linear-gradient(135deg, #a78bfa, #8b5cf6);
  color: #ffffff;
  border: 1px solid #c4b5fd;
  border-radius: 4px;
  font-size: 12px;
  font-weight: 500;
  padding: 6px 14px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-left: auto;
}
.btn-auto-gen:hover:not(:disabled) {
  background: linear-gradient(135deg, #c4b5fd, #a78bfa);
}
.btn-auto-gen:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
.spinner {
  display: inline-block;
  width: 12px;
  height: 12px;
  border: 2px solid rgba(255,255,255,0.3);
  border-top-color: #fff;
  border-radius: 50%;
  animation: dim-spin 0.6s linear infinite;
}
@keyframes dim-spin {
  to { transform: rotate(360deg); }
}

.dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 14px 20px;
  border-top: 1px solid #e2e6ec;
}
</style>
