import { defineStore } from 'pinia'
import { ref } from 'vue'

const MAX_LLM_CALLS = 500

export const useDebugStore = defineStore('debug', () => {
  // LLM 调用记录列表（最新的在最后）
  const llmCalls = ref([])
  // 当前是否处于调试暂停状态（等待用户点击下一步）
  const waitingStep = ref(false)
  // 当前暂停节点标签（如 diverge_round_1 / micro_round_3 / macro_round_0）
  const currentPauseLabel = ref('')
  const currentPausePhase = ref('')

  function addLlmCall(record) {
    // 给每条记录生成唯一 ID，方便前端 key / 展开状态
    const id = `${record.timestamp || Date.now()}_${llmCalls.value.length}`
    llmCalls.value.push({ _id: id, ...record })
    if (llmCalls.value.length > MAX_LLM_CALLS) {
      llmCalls.value.splice(0, llmCalls.value.length - MAX_LLM_CALLS)
    }
  }

  function setWaiting(flag, label = '', phase = '') {
    waitingStep.value = !!flag
    currentPauseLabel.value = label || ''
    currentPausePhase.value = phase || ''
  }

  function clearCalls() {
    llmCalls.value = []
  }

  function reset() {
    llmCalls.value = []
    waitingStep.value = false
    currentPauseLabel.value = ''
    currentPausePhase.value = ''
  }

  return {
    llmCalls,
    waitingStep,
    currentPauseLabel,
    currentPausePhase,
    addLlmCall,
    setWaiting,
    clearCalls,
    reset
  }
})
