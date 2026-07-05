import { defineStore } from 'pinia'
import { ref, watch } from 'vue'
import { createLogger } from '../utils/logger'

const logger = createLogger('Debug')

const MAX_LLM_CALLS = 500
const CACHE_STORAGE_KEY = 'aibrainstorm_explicit_cache'

export const useDebugStore = defineStore('debug', () => {
  // LLM 调用记录列表（最新的在最后）
  const llmCalls = ref([])
  // 当前是否处于调试暂停状态（等待用户点击下一步）
  const waitingStep = ref(false)
  // 当前暂停节点标签（如 diverge_round_1 / micro_round_3 / macro_round_0）
  const currentPauseLabel = ref('')
  const currentPausePhase = ref('')

  // 显式缓存开关（持久化到 localStorage，默认开启）
  const explicitCacheEnabled = ref(
    localStorage.getItem(CACHE_STORAGE_KEY) !== 'false'
  )
  watch(explicitCacheEnabled, (val) => {
    localStorage.setItem(CACHE_STORAGE_KEY, val ? 'true' : 'false')
  })

  // 缓存 Token 累计统计
  const totalCachedTokens = ref(0)
  const totalCacheCreationTokens = ref(0)

  function addLlmCall(record) {
    // 给每条记录生成唯一 ID，方便前端 key / 展开状态
    const id = `${record.timestamp || Date.now()}_${llmCalls.value.length}`
    llmCalls.value.push({ _id: id, ...record })
    if (llmCalls.value.length > MAX_LLM_CALLS) {
      llmCalls.value.splice(0, llmCalls.value.length - MAX_LLM_CALLS)
    }

    // 累计缓存统计
    const cacheInfo = record.cache_info || {}
    totalCachedTokens.value += cacheInfo.cached_tokens || 0
    totalCacheCreationTokens.value += cacheInfo.cache_creation_input_tokens || 0
  }

  function setWaiting(flag, label = '', phase = '') {
    waitingStep.value = !!flag
    currentPauseLabel.value = label || ''
    currentPausePhase.value = phase || ''
  }

  function clearCalls() {
    llmCalls.value = []
    totalCachedTokens.value = 0
    totalCacheCreationTokens.value = 0
  }

  async function restoreLlmCallsFromApi(sessionApi) {
    try {
      const resp = await sessionApi.getSessionLlmCalls()
      const records = Array.isArray(resp.data) ? resp.data : (Array.isArray(resp) ? resp : [])
      llmCalls.value = []
      totalCachedTokens.value = 0
      totalCacheCreationTokens.value = 0
      for (const record of records) {
        addLlmCall(record)
      }
    } catch (e) {
      logger.warn('恢复 LLM 调用历史失败:', e)
    }
  }

  function reset() {
    llmCalls.value = []
    waitingStep.value = false
    currentPauseLabel.value = ''
    currentPausePhase.value = ''
    totalCachedTokens.value = 0
    totalCacheCreationTokens.value = 0
  }

  return {
    llmCalls,
    waitingStep,
    currentPauseLabel,
    currentPausePhase,
    explicitCacheEnabled,
    totalCachedTokens,
    totalCacheCreationTokens,
    addLlmCall,
    setWaiting,
    clearCalls,
    restoreLlmCallsFromApi,
    reset
  }
})
