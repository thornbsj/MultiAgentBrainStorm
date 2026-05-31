import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { agentsApi } from '../api/index.js'

export const useAgentsStore = defineStore('agents', () => {
  // 发散轮与标准轮的 Agent 列表（后端 config/agents_div 与 config/agents_conv 分别加载）
  const agentsDiv = ref([])
  const agentsConv = ref([])
  const loading = ref(false)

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
    loading.value = true
    try {
      const res = await agentsApi.getAll()
      // 后端返回格式：{ divergence: [...], convergence: [...] }
      const data = res.data || {}
      agentsDiv.value = Array.isArray(data.divergence) ? data.divergence : []
      agentsConv.value = Array.isArray(data.convergence) ? data.convergence : []
    } catch (e) {
      console.error('Failed to fetch agents:', e)
    } finally {
      loading.value = false
    }
  }

  function updateAgentStatus(agentId, status) {
    // 同一 id 的 Agent 可能同时存在于发散轮和标准轮，两边都需要更新
    for (const list of [agentsDiv.value, agentsConv.value]) {
      const agent = list.find(a => a.id === agentId)
      if (agent) agent.status = status
    }
  }

  return {
    agentsDiv, agentsConv, agents, loading,
    fetchAgents, updateAgentStatus
  }
})
