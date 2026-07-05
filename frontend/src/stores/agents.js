import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { agentsApi, sessionApi } from '../api/index.js'
import { createLogger } from '../utils/logger'

const logger = createLogger('Agents')

export const useAgentsStore = defineStore('agents', () => {
  // 发散轮与标准轮的 Agent 列表（后端 config/agents_div 与 config/agents_conv 分别加载）
  const agentsDiv = ref([])
  const agentsConv = ref([])
  const loading = ref(false)

  // 会话运行前的全量列表备份（会话结束时用于恢复）
  let _savedAgentsDiv = null
  let _savedAgentsConv = null
  // 是否处于会话模式（防止页面切换时 fetchAgents 覆盖会话 Agent）
  const _inSession = ref(false)
  // 请求代数计数器：丢弃迟到的旧响应，避免竞态用陈旧数据覆盖最新列表
  let _fetchGeneration = 0

  // 兼容性：合并两组 Agent（按 id 去重，发散轮优先）
  const agents = computed(() => {
    const seen = new Set()
    const result = []
    for (const a of [...agentsDiv.value, ...agentsConv.value]) {
      if (!seen.has(a.id)) {
        seen.add(a.id)
        result.push(a)
      }
    }
    return result
  })

  async function fetchAgents() {
    const gen = ++_fetchGeneration
    loading.value = true
    try {
      // 会话运行中：拉取会话实际参与者，不覆盖为全量列表
      if (_inSession.value) {
        const resp = await sessionApi.getAgents()
        if (gen !== _fetchGeneration) return  // 旧响应，丢弃
        const data = resp.data || {}
        const div = Array.isArray(data.divergence) ? data.divergence : []
        const conv = Array.isArray(data.convergence) ? data.convergence : []
        // 仅当 API 返回了数据才替换（会话刚结束时可能返回空）
        if (div.length > 0 || conv.length > 0) {
          agentsDiv.value = div
          agentsConv.value = conv
        }
        return
      }

      const res = await agentsApi.getAll()
      if (gen !== _fetchGeneration) return  // 旧响应，丢弃
      // 后端返回格式：{ divergence: [...], convergence: [...] }
      const data = res.data || {}
      agentsDiv.value = Array.isArray(data.divergence) ? data.divergence : []
      agentsConv.value = Array.isArray(data.convergence) ? data.convergence : []
    } catch (e) {
      if (gen !== _fetchGeneration) return  // 旧请求的错误不要影响当前状态
      logger.error('Failed to fetch agents:', e)
    } finally {
      if (gen === _fetchGeneration) loading.value = false
    }
  }

  async function reloadAgents() {
    // 显式重新加载（智能生成完成后调用）
    return fetchAgents()
  }

  /**
   * 会话启动时，将显示列表替换为实际参与的 Agent。
   * 同时备份当前全量列表，以便会话结束时恢复。
   */
  function setSessionAgents(div, conv) {
    // 只在首次替换时备份（避免重复覆盖备份）
    if (_savedAgentsDiv === null) {
      _savedAgentsDiv = [...agentsDiv.value]
      _savedAgentsConv = [...agentsConv.value]
    }
    _inSession.value = true
    agentsDiv.value = Array.isArray(div) ? div : []
    agentsConv.value = Array.isArray(conv) ? conv : []
    logger.debug('Session agents set:', agentsDiv.value.length, 'div,', agentsConv.value.length, 'conv')
  }

  /**
   * 会话结束时，从备份恢复全量 Agent 列表。
   */
  function restoreFromConfig() {
    _inSession.value = false
    if (_savedAgentsDiv !== null) {
      agentsDiv.value = _savedAgentsDiv
      agentsConv.value = _savedAgentsConv
      _savedAgentsDiv = null
      _savedAgentsConv = null
      logger.debug('Agents restored from config backup')
    }
  }

  function updateAgentStatus(agentId, status) {
    // 同一 id 的 Agent 可能同时存在于发散轮和标准轮，两边都需要更新
    for (const list of [agentsDiv.value, agentsConv.value]) {
      const agent = list.find(a => a.id === agentId)
      if (agent) agent.status = status
    }
  }

  async function updateAgentDimensions(agentId, phase, dimensionKeys) {
    try {
      const resp = await agentsApi.update(agentId, { eval_dimension_keys: dimensionKeys, phase })
      const updated = resp.data || {}
      // 更新本地状态
      const list = phase === 'div' ? agentsDiv.value : agentsConv.value
      const agent = list.find(a => a.id === agentId)
      if (agent) {
        agent.eval_dimension_keys = updated.eval_dimension_keys || dimensionKeys
        logger.info(`Agent ${agentId} dimensions updated:`, agent.eval_dimension_keys)
      } else {
        logger.warn(`Agent ${agentId} not found in ${phase} list for local update`)
      }
      return true
    } catch (e) {
      logger.error(`Failed to update agent ${agentId} dimensions:`, e)
      return false
    }
  }

  return {
    agentsDiv, agentsConv, agents, loading,
    fetchAgents, reloadAgents, updateAgentStatus, updateAgentDimensions,
    setSessionAgents, restoreFromConfig
  }
})
