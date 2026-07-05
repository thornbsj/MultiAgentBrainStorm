<template>
  <!-- 快照选择对话框 -->
  <div v-if="visible" class="modal-overlay" @click.self="emit('update:visible', false)">
    <div class="modal-content snapshot-modal">
      <div class="modal-header">
        <h3>加载快照</h3>
        <button class="modal-close" @click="emit('update:visible', false)">&#215;</button>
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
            <div class="snapshot-item-content">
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
            <button
              class="btn-delete"
              title="删除快照"
              @click.stop="handleDeleteSnapshot(snap)"
            >&#215;</button>
          </div>
        </div>
      </div>
      <div class="modal-footer">
        <button class="btn btn-ghost" @click="emit('update:visible', false)">取消</button>
        <button
          class="btn btn-primary"
          :disabled="!selectedSnapshot"
          @click="handleLoadSnapshot"
        >加载选中快照</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import { useSessionStore } from '../stores/session.js'
import { useDebugStore } from '../stores/debug.js'
import { sessionApi, snapshotApi } from '../api/index.js'
import { createLogger } from '../utils/logger.js'

const logger = createLogger('SnapshotManager')

const sessionStore = useSessionStore()
const debugStore = useDebugStore()

const props = defineProps({
  visible: {
    type: Boolean,
    default: false
  },
  autoMode: {
    type: Boolean,
    default: false
  }
})

const emit = defineEmits(['update:visible', 'snapshot-loaded'])

// ── Internal state ──
const snapshots = ref([])
const selectedSnapshot = ref('')
const selectedSnapshotSessionId = ref('')
const loadingSnapshots = ref(false)
const pendingSnapshotResume = ref(null) // { sid, snapshotName } — set after load, cleared on resume

// ── Public API for parent ──

function handleOpenSnapshotDialog() {
  if (props.autoMode) {
    alert('自动模式不支持加载快照')
    return
  }
  if (sessionStore.status !== 'idle' && !debugStore.waitingStep) {
    alert('仅在空闲或等待下一步时可加载快照')
    return
  }
  emit('update:visible', true)
}

function clearPendingResume() {
  pendingSnapshotResume.value = null
}

function hasPendingResume() {
  return pendingSnapshotResume.value !== null
}

async function doResumeSnapshot() {
  if (!pendingSnapshotResume.value) return
  const { sid, snapshotName } = pendingSnapshotResume.value
  pendingSnapshotResume.value = null
  debugStore.setWaiting(false, '', '')
  try {
    await snapshotApi.resume(sid, snapshotName)
  } catch (e) {
    logger.error('Resume snapshot failed:', e)
    alert('恢复快照失败: ' + (e.response?.data?.detail || e.message || e))
  }
}

// ── Internal functions ──

async function loadSnapshots() {
  loadingSnapshots.value = true
  try {
    const response = await snapshotApi.list()
    const result = response.data
    snapshots.value = result.snapshots || []
    logger.debug('Loaded snapshots:', result)
  } catch (e) {
    logger.error('Load snapshots failed:', e)
    alert('加载快照列表失败: ' + (e.message || e))
  } finally {
    loadingSnapshots.value = false
  }
}

async function handleDeleteSnapshot(snap) {
  if (!confirm(`确定要删除快照「${snap.snapshot_name}」吗？此操作不可撤销。`)) {
    return
  }
  try {
    await snapshotApi.delete(snap.session_id, snap.snapshot_name)
    logger.debug('Snapshot deleted:', snap.snapshot_name)
    if (selectedSnapshot.value === snap.snapshot_name && selectedSnapshotSessionId.value === snap.session_id) {
      selectedSnapshot.value = ''
      selectedSnapshotSessionId.value = ''
    }
    await loadSnapshots()
  } catch (e) {
    logger.error('Delete snapshot failed:', e)
    alert('删除快照失败: ' + (e.response?.data?.detail || e.message || e))
  }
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
    logger.debug('Snapshot loaded:', loadResult)

    const sid = loadResult.session_state?.session_id || sessionStore.sessionId
    const phase = loadResult.session_state?.phase || ''

    // 关闭对话框
    emit('update:visible', false)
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
    logger.error('Load snapshot failed:', e)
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

// 监听对话框打开，加载快照列表
watch(() => props.visible, (newVal) => {
  if (newVal) {
    selectedSnapshot.value = ''
    selectedSnapshotSessionId.value = ''
    loadSnapshots()
  }
})

defineExpose({
  handleOpenSnapshotDialog,
  hasPendingResume,
  doResumeSnapshot,
  clearPendingResume
})
</script>

<style scoped>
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
  display: flex;
  align-items: flex-start;
  gap: 8px;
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

.snapshot-item-content {
  flex: 1;
  min-width: 0;
}

.btn-delete {
  background: none;
  border: 1px solid transparent;
  border-radius: 4px;
  color: #c9cdd6;
  font-size: 18px;
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: all 0.2s;
  padding: 0;
  line-height: 1;
}
.btn-delete:hover {
  color: #ff4d4f;
  border-color: #ff4d4f;
  background: #fff1f0;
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
</style>
