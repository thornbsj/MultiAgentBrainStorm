<template>
  <div v-if="visible" class="gen-overlay" @click.self="handleClose">
    <div class="gen-dialog">
      <div class="gen-header">
        <h3 class="gen-title">
          <span class="gen-icon">⚡</span>
          {{ stage === 'recommend' ? '智能 Agent 生成' : '正在生成 Skill' }}
        </h3>
        <button class="modal-close" @click="handleClose" :disabled="stage === 'generating'">×</button>
      </div>

      <!-- ─── 阶段 1：推荐 ─── -->
      <div v-if="stage === 'recommend'" class="gen-body">
        <p class="gen-hint">
          主题：<b>{{ topic }}</b>
          <span v-if="topicDescription" class="gen-hint-desc"> · {{ topicDescription.slice(0, 60) }}{{ topicDescription.length > 60 ? '...' : '' }}</span>
        </p>

        <div class="gen-loading" v-if="loadingRecommend">
          <span class="loading-spinner"></span>
          <span>正在推荐候选角色（发散轮 + 标准轮）...</span>
        </div>

        <div v-else class="gen-columns">
          <CandidateColumn
            v-model:candidates="divCandidates"
            phase="div"
            label="🎨 发散轮候选"
            @reorder="handleReorder('div', $event)"
          />
          <CandidateColumn
            v-model:candidates="convCandidates"
            phase="conv"
            label="🎯 标准轮候选"
            :eval-dimensions="evalDimensions"
            @reorder="handleReorder('conv', $event)"
          />
        </div>

        <div v-if="errorMsg" class="gen-error">{{ errorMsg }}</div>
      </div>

      <!-- ─── 阶段 2：生成 ─── -->
      <div v-else class="gen-body">
        <GenerateProgress
          :progress-list="progressList"
          :confirmed-total="confirmedTotal"
          :error-msg="errorMsg"
        />
      </div>

      <!-- ─── Footer ─── -->
      <div class="gen-footer">
        <button
          v-if="stage === 'recommend'"
          class="btn btn-ghost"
          @click="handleClose"
          :disabled="loadingRecommend"
        >取消</button>
        <button
          v-if="stage === 'recommend'"
          class="btn btn-primary"
          @click="handleConfirmGenerate"
          :disabled="loadingRecommend || totalSelected === 0"
        >
          下一步：生成 Skill ({{ totalSelected }})
        </button>
        <button
          v-if="stage === 'done'"
          class="btn btn-ghost"
          @click="handleClose"
        >关闭</button>
        <button
          v-if="stage === 'done'"
          class="btn btn-primary"
          @click="handleFinish"
        >完成并刷新 Agent 列表</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { agentsApi, dimensionApi } from '../api/index.js'
import { useAgentsStore } from '../stores/agents.js'
import CandidateColumn from './CandidateColumn.vue'
import GenerateProgress from './GenerateProgress.vue'

const props = defineProps({
  visible: Boolean,
  topic: { type: String, default: '' },
  topicDescription: { type: String, default: '' },
  evalDimensions: { type: Array, default: () => [] }
})

const emit = defineEmits(['close', 'generated'])

const agentsStore = useAgentsStore()

const stage = ref('recommend') // recommend | generating | done
const loadingRecommend = ref(false)
const errorMsg = ref('')

const divCandidates = ref([])
const convCandidates = ref([])
const evalDimensions = ref([])

const progressList = ref([]) // [{ phase, name, status, error }]

// ── Derived state ──
const totalSelected = computed(
  () => selectedCount(divCandidates.value) + selectedCount(convCandidates.value)
)
const confirmedTotal = computed(() => progressList.value.length)

function selectedCount(list) {
  return list.filter(c => c.checked).length
}

// ── 对话框打开时重置状态并拉取候选 ──
watch(
  () => props.visible,
  async (val) => {
    if (!val) return
    stage.value = 'recommend'
    errorMsg.value = ''
    divCandidates.value = []
    convCandidates.value = []
    evalDimensions.value = []
    progressList.value = []
    await fetchCandidates()
  }
)

async function fetchCandidates() {
  loadingRecommend.value = true
  errorMsg.value = ''
  try {
    // 先获取评分维度（用于标准轮推荐）
    let dims = null
    try {
      const dimResp = await dimensionApi.get()
      dims = dimResp.data?.dimensions || null
      if (dims) evalDimensions.value = dims
    } catch (e) {
      console.warn('[AgentGenerate] 加载评分维度失败:', e)
    }

    const [divRes, convRes] = await Promise.all([
      agentsApi.generateCandidates({
        topic: props.topic,
        description: props.topicDescription,
        phase: 'div'
      }),
      agentsApi.generateCandidates({
        topic: props.topic,
        description: props.topicDescription,
        phase: 'conv',
        evalDimensions: dims
      })
    ])
    divCandidates.value = (divRes.data?.candidates || []).map(c => ({
      ...c, checked: true
    }))
    convCandidates.value = (convRes.data?.candidates || []).map(c => ({
      ...c, checked: true
    }))
  } catch (e) {
    errorMsg.value = '推荐失败：' + (e.response?.data?.detail || e.message || e)
  } finally {
    loadingRecommend.value = false
  }
}

// ── 拖拽排序（由 CandidateColumn 通过 reorder 事件触发） ──
function handleReorder(phase, { from, to }) {
  const list = phase === 'div' ? divCandidates : convCandidates
  const arr = list.value
  const dragged = arr.splice(from, 1)[0]
  arr.splice(to, 0, dragged)
}

// ── 生成 Skill ──
async function handleConfirmGenerate() {
  const confirmedDiv = divCandidates.value.filter(c => c.checked).map(c => ({ name: c.name, summary: c.summary }))
  const confirmedConv = convCandidates.value.filter(c => c.checked).map(c => ({
    name: c.name,
    summary: c.summary,
    eval_dimension_keys: c.eval_dimension_keys || []
  }))
  const total = confirmedDiv.length + confirmedConv.length
  if (total === 0) {
    errorMsg.value = '至少选择一个角色'
    return
  }

  // 验证标准轮候选角色是否都选择了至少1个评估维度
  const uncheckedDims = confirmedConv.filter(c => !c.eval_dimension_keys || c.eval_dimension_keys.length === 0)
  if (uncheckedDims.length > 0) {
    errorMsg.value = `标准轮角色「${uncheckedDims.map(c => c.name).join('、')}」未选择评估维度，必须选择至少1个维度`
    return
  }

  // 生成前重新从持久化配置读取评分维度，确保使用最新的评分标准
  // （避免前端缓存/props 陈旧导致生成结果仍采用修改前的维度）
  let freshEvalDimensions = props.evalDimensions || []
  if (confirmedConv.length > 0) {
    try {
      const dimResp = await dimensionApi.get()
      const dims = dimResp.data?.dimensions || []
      if (dims.length > 0) {
        freshEvalDimensions = dims
      }
    } catch (e) {
      // 拉取失败时降级使用 props，不阻塞生成
      console.warn('[AgentGenerate] 加载持久化评分维度失败，使用本地缓存:', e)
    }
  }

  // 如果有标准轮候选，弹出确认对话框展示主题和评分维度
  if (confirmedConv.length > 0) {
    const dimLabels = freshEvalDimensions
      .map(d => d.label || d.key || '?')
      .join('、') || '（未配置评分维度）'
    const dimMap = {}
    freshEvalDimensions.forEach(d => { dimMap[d.key] = d.label || d.key })
    const agentDimDetails = confirmedConv.map(c => {
      const keys = (c.eval_dimension_keys || []).map(k => dimMap[k] || k).join('、')
      return `  · ${c.name} → ${keys || '（未分配）'}`
    }).join('\n')
    const msg = `即将根据以下信息生成 Agent：\n\n主题：${props.topic}\n评分维度：${dimLabels}\n\n标准轮角色维度分配：\n${agentDimDetails}\n\n确认继续？`
    if (!confirm(msg)) return
  }

  stage.value = 'generating'
  errorMsg.value = ''

  progressList.value = [
    ...confirmedDiv.map(c => ({ phase: 'div', name: c.name, status: 'pending', error: '' })),
    ...confirmedConv.map(c => ({ phase: 'conv', name: c.name, status: 'pending', error: '' }))
  ]

  // 所有角色标为 generating
  progressList.value.forEach(p => { p.status = 'generating' })

  try {
    const calls = []
    if (confirmedDiv.length) {
      calls.push(
        agentsApi.generateSkills({
          agents: confirmedDiv,
          topic: props.topic,
          description: props.topicDescription,
          phase: 'div'
        }).then(res => {
          applyProgress('div', res.data)
        }).catch(err => {
          markPhaseError('div', err)
        })
      )
    }
    if (confirmedConv.length) {
      calls.push(
        agentsApi.generateSkills({
          agents: confirmedConv,
          topic: props.topic,
          description: props.topicDescription,
          phase: 'conv',
          eval_dimensions: freshEvalDimensions
        }).then(res => {
          applyProgress('conv', res.data)
        }).catch(err => {
          markPhaseError('conv', err)
        })
      )
    }
    await Promise.all(calls)

    // 生成完成后显式重新加载 Agent 列表，确保前端 store 与磁盘一致。
    // 避免仅依赖 WS agents_reloaded 事件导致的竞态：div 阶段先完成时
    // 会触发 reload，但此时 conv 目录可能尚未写入，读到空列表，
    // 导致"维度"勾选等 UI 状态陈旧，需等待 WS 重连才恢复。
    try {
      await agentsStore.reloadAgents()
    } catch (e) {
      console.warn('[AgentGenerate] reloadAgents after generate failed:', e)
    }
  } catch (e) {
    errorMsg.value = '生成请求失败：' + (e.message || e)
  } finally {
    stage.value = 'done'
  }
}

function applyProgress(phase, data) {
  const okIds = data?.agent_ids || []
  const errors = data?.errors || {}
  for (const p of progressList.value) {
    if (p.phase !== phase) continue
    // 简单策略：按顺序匹配成功 id，剩余的若不在 errors 中视为成功
    if (okIds.length > 0) {
      p.status = 'done'
      okIds.shift()
    }
  }
  // 处理显式错误
  const errorNames = Object.keys(errors)
  for (const name of errorNames) {
    // 通过 agent id 匹配（id 由后端生成，这里通过 index 回推）
    const match = progressList.value.find(p => p.phase === phase && p.status !== 'done' && !p.error)
    if (match) {
      match.status = 'error'
      match.error = errors[name]
    }
  }
}

function markPhaseError(phase, err) {
  const msg = err.response?.data?.detail || err.message || String(err)
  for (const p of progressList.value) {
    if (p.phase === phase && p.status === 'generating') {
      p.status = 'error'
      p.error = msg
    }
  }
}

async function handleFinish() {
  emit('generated')
  handleClose()
}

function handleClose() {
  if (stage.value === 'generating') return
  emit('close')
}
</script>

<style scoped>
.gen-overlay {
  position: fixed;
  inset: 0;
  z-index: 1010;
  background: rgba(0, 0, 0, 0.4);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
}

.gen-dialog {
  background: #ffffff;
  border-radius: 12px;
  width: 880px;
  max-width: 94vw;
  max-height: 85vh;
  display: flex;
  flex-direction: column;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.2);
}

.gen-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 18px 24px;
  border-bottom: 1px solid #e2e6ec;
}

.gen-title {
  margin: 0;
  color: #111827;
  font-size: 17px;
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 8px;
}

.gen-icon {
  background: linear-gradient(135deg, #fbbf24, #f59e0b);
  color: white;
  width: 26px;
  height: 26px;
  border-radius: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 14px;
}

.modal-close {
  background: none;
  border: none;
  color: #8896ab;
  font-size: 24px;
  cursor: pointer;
  padding: 0;
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  transition: all 0.15s;
}
.modal-close:hover:not(:disabled) { background: #e2e6ec; color: #1a202c; }
.modal-close:disabled { opacity: 0.3; cursor: not-allowed; }

.gen-body {
  padding: 16px 24px;
  overflow-y: auto;
  flex: 1;
}

.gen-hint {
  margin: 0 0 12px 0;
  font-size: 13px;
  color: #5a6577;
  line-height: 1.5;
}
.gen-hint-desc { color: #8896ab; }

.gen-loading {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 40px;
  justify-content: center;
  color: #5a6577;
}

.gen-columns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

.gen-error {
  margin-top: 12px;
  padding: 10px 14px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 6px;
  color: #b91c1c;
  font-size: 12px;
}

.gen-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 14px 24px;
  border-top: 1px solid #e2e6ec;
}

.btn {
  border: none;
  border-radius: 5px;
  padding: 8px 18px;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.15s;
  font-weight: 500;
}
.btn:disabled { opacity: 0.4; cursor: not-allowed; }
.btn-ghost {
  background: transparent;
  color: #5a6577;
  border: 1px solid #e2e6ec;
}
.btn-ghost:hover:not(:disabled) { background: #f3f4f6; color: #1a202c; }
.btn-primary {
  background: linear-gradient(135deg, #60a5fa, #3b82f6);
  color: white;
}
.btn-primary:hover:not(:disabled) {
  background: linear-gradient(135deg, #3b82f6, #2563eb);
}

.loading-spinner {
  width: 14px;
  height: 14px;
  border: 2px solid rgba(79, 156, 249, 0.3);
  border-top-color: #4f9cf9;
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }
</style>
