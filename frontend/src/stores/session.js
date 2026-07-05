import { defineStore } from 'pinia'
import { ref } from 'vue'
import { useAgentsStore } from './agents.js'
import { useGraphStore } from './graph.js'
import { useDebugStore } from './debug.js'
import { createLogger } from '../utils/logger'

const logger = createLogger('Session')

export const useSessionStore = defineStore('session', () => {
  const status = ref('idle') // idle | running | paused | done
  const sessionId = ref(null)
  const currentRound = ref(0)
  const currentMode = ref('diverge')
  const topic = ref('')
  const bubbles = ref([])

  // 两阶段流程状态
  const phase = ref('idle')           // 'idle' | 'divergence' | 'convergence' | 'done'
  const macroIndex = ref(0)           // 当前大回合索引
  const microRound = ref(0)           // 当前小回合数
  const currentTopic = ref('')        // 当前讨论的论点
  const sortedTopics = ref([])        // 论点列表

  // 论点审查弹窗状态
  const showTopicReview = ref(false)
  const reviewTopics = ref([])

  // Token 统计
  const tokenStats = ref({
    promptTokens: 0,
    completionTokens: 0,
    totalTokens: 0,
    llmCalls: 0
  })

  // 会话配置（与 ControlPanel 共享）
  const sessionConfig = ref({
    agent_ids_div: [],
    agent_ids_conv: [],
    // 完整配置参数（用于在会话生命周期内保持用户设置）
    max_div_rounds: 3,
    max_raw_ideas: 15,
    working_memory_window: 3,
    conclusion_similarity_threshold: 0.85,
    debug_mode: true,
    eval_traversal_order: 'bottom_up',
    conv_guidance: '',
    eval_dimensions: [],
    baseline_mode: false,
    diverge_max_original: 2,
    diverge_max_derivative: 1,
    deep_cultivate_max_derivative: 2,
    deep_cultivate_max_original: 1,
  })

  function addBubble(bubble) {
    bubbles.value.push({
      id: Date.now() + Math.random(),
      ...bubble
    })
  }

  function setStatus(s) { status.value = s }
  function setRound(r) { currentRound.value = r }
  function setMode(m) { currentMode.value = m }
  function setSessionId(id) { sessionId.value = id }
  function setTopic(t) { topic.value = t }

  function setPhase(p) { phase.value = p }
  function setMacroIndex(index) { macroIndex.value = index }
  function setMicroRound(round) { microRound.value = round }
  function setCurrentTopic(t) { currentTopic.value = t }
  function setSortedTopics(topics) { sortedTopics.value = topics }

  function addTokenStats(usage) {
    if (!usage) return
    tokenStats.value.promptTokens += usage.input_tokens || usage.prompt_tokens || 0
    tokenStats.value.completionTokens += usage.output_tokens || usage.completion_tokens || 0
    tokenStats.value.totalTokens += usage.total_tokens || 0
    tokenStats.value.llmCalls += 1
  }

  function setSessionConfig(cfg) {
    // 直接修改属性，保持响应式引用
    if (cfg.agent_ids_div !== undefined) {
      sessionConfig.value.agent_ids_div = cfg.agent_ids_div
    }
    if (cfg.agent_ids_conv !== undefined) {
      sessionConfig.value.agent_ids_conv = cfg.agent_ids_conv
    }
    // 同步其他配置参数
    if (cfg.max_div_rounds !== undefined) sessionConfig.value.max_div_rounds = cfg.max_div_rounds
    if (cfg.max_raw_ideas !== undefined) sessionConfig.value.max_raw_ideas = cfg.max_raw_ideas
    if (cfg.working_memory_window !== undefined) sessionConfig.value.working_memory_window = cfg.working_memory_window
    if (cfg.conclusion_similarity_threshold !== undefined) sessionConfig.value.conclusion_similarity_threshold = cfg.conclusion_similarity_threshold
    if (cfg.debug_mode !== undefined) sessionConfig.value.debug_mode = cfg.debug_mode
    if (cfg.eval_traversal_order !== undefined) sessionConfig.value.eval_traversal_order = cfg.eval_traversal_order
    if (cfg.conv_guidance !== undefined) sessionConfig.value.conv_guidance = cfg.conv_guidance
    if (cfg.eval_dimensions !== undefined) sessionConfig.value.eval_dimensions = cfg.eval_dimensions
    if (cfg.baseline_mode !== undefined) sessionConfig.value.baseline_mode = cfg.baseline_mode
    if (cfg.diverge_max_original !== undefined) sessionConfig.value.diverge_max_original = cfg.diverge_max_original
    if (cfg.diverge_max_derivative !== undefined) sessionConfig.value.diverge_max_derivative = cfg.diverge_max_derivative
    if (cfg.deep_cultivate_max_derivative !== undefined) sessionConfig.value.deep_cultivate_max_derivative = cfg.deep_cultivate_max_derivative
    if (cfg.deep_cultivate_max_original !== undefined) sessionConfig.value.deep_cultivate_max_original = cfg.deep_cultivate_max_original
  }

  /**
   * 从后端 REST API 同步会话状态
   * 用于页面加载、WebSocket 重连后恢复状态
   */
  async function syncSessionState(sessionApi) {
    logger.debug('syncSessionState called')
    try {
      const resp = await sessionApi.getStatus()
      const state = resp.data
      logger.debug('syncSessionState received state:', state ? JSON.parse(JSON.stringify(state)) : 'undefined')
      logger.debug('backend config:', state?.config ? JSON.parse(JSON.stringify(state.config)) : 'undefined / null')
      if (!state || !state.session_id) {
        // 后端无活跃会话
        // 如果前端有 sessionId 但后端没有，说明后端已重置，前端也应重置
        if (sessionId.value) {
          logger.debug('backend has no session, resetting frontend')
          reset()
        }
        return { synced: false, reason: 'no_active_session' }
      }

      // 如果前端已有不同 sessionId，说明是不同会话，覆盖
      // 如果前端是 idle 或同一 sessionId，继续同步
      if (sessionId.value && sessionId.value !== state.session_id) {
        // 不同会话，先重置
        reset()
      }

      sessionId.value = state.session_id
      setStatus(state.status || 'idle')
      setPhase(state.phase || 'idle')
      currentRound.value = state.current_round || 0
      currentMode.value = state.current_mode || 'diverge'
      macroIndex.value = state.current_macro_index || 0
      microRound.value = state.current_micro_round || 0

      if (state.sorted_topics) {
        sortedTopics.value = state.sorted_topics
      }

      // 如果后端正在等待用户确认论点，自动显示审查对话框
      if (state.waiting_for_confirmation && state.sorted_topics) {
        reviewTopics.value = state.sorted_topics
        showTopicReview.value = true
      }

      // 从 config 中提取 topic 和完整配置
      const cfg = state.config || {}
      logger.debug('syncSessionState config from backend:', JSON.parse(JSON.stringify(cfg)))
      if (cfg.topic) {
        topic.value = cfg.topic
      }
      // 同步完整配置到 sessionStore（包括 max_div_rounds 等参数）
      if (Object.keys(cfg).length > 0) {
        setSessionConfig(cfg)
      }

      // 会话运行时，拉取实际参与的 Agent 列表并更新 agentsStore
      if (state.status === 'running' || state.status === 'paused') {
        try {
          const agentsResp = await sessionApi.getAgents()
          const agentsData = agentsResp.data || {}
          const agentsStore = useAgentsStore()
          agentsStore.setSessionAgents(
            agentsData.divergence || [],
            agentsData.convergence || []
          )
        } catch (agentsErr) {
          logger.error('拉取会话 Agent 列表失败:', agentsErr)
        }

        // 重新加载知识图谱，防止重连后图谱面板为空或过期
        const graphStore = useGraphStore()
        await graphStore.loadGraph()
      }

      // 恢复调试暂停状态（debug_step_waiting 由后端 get_session_state 提供）
      const debugStore = useDebugStore()
      if (state.debug_step_waiting && state.status === 'running') {
        debugStore.setWaiting(true, '', state.phase || '')
      } else if (!state.debug_step_waiting) {
        debugStore.setWaiting(false, '', '')
      }

      // 从后端恢复当前会话的 LLM 调用历史，防止 WebSocket 断连后调试页面数据丢失
      await debugStore.restoreLlmCallsFromApi(sessionApi)

      return { synced: true, state }
    } catch (e) {
      logger.error('同步会话状态失败:', e)
      return { synced: false, reason: 'api_error', error: e }
    }
  }

  function reset() {
    status.value = 'idle'
    sessionId.value = null
    currentRound.value = 0
    currentMode.value = 'diverge'
    bubbles.value = []
    phase.value = 'idle'
    macroIndex.value = 0
    microRound.value = 0
    currentTopic.value = ''
    sortedTopics.value = []
    showTopicReview.value = false
    reviewTopics.value = []
    tokenStats.value = {
      promptTokens: 0,
      completionTokens: 0,
      totalTokens: 0,
      llmCalls: 0
    }
    sessionConfig.value = {
      agent_ids_div: [],
      agent_ids_conv: [],
      max_div_rounds: 3,
      max_raw_ideas: 15,
      working_memory_window: 3,
      conclusion_similarity_threshold: 0.85,
      debug_mode: true,
      eval_traversal_order: 'bottom_up',
      conv_guidance: '',
      eval_dimensions: [],
      baseline_mode: false,
      diverge_max_original: 2,
      diverge_max_derivative: 1,
      deep_cultivate_max_derivative: 2,
      deep_cultivate_max_original: 1,
    }
    // 会话结束，恢复全量 Agent 列表
    const agentsStore = useAgentsStore()
    agentsStore.restoreFromConfig()
  }

  return {
    status, sessionId, currentRound, currentMode, topic, bubbles,
    phase, macroIndex, microRound, currentTopic, sortedTopics,
    showTopicReview, reviewTopics, tokenStats, sessionConfig,
    addBubble, setStatus, setRound, setMode, setSessionId, setTopic,
    setPhase, setMacroIndex, setMicroRound, setCurrentTopic, setSortedTopics, addTokenStats, setSessionConfig,
    syncSessionState,
    reset
  }
})
