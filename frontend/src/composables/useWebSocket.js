import { ref } from 'vue'
import { useSessionStore } from '../stores/session.js'
import { useAgentsStore } from '../stores/agents.js'
import { useGraphStore } from '../stores/graph.js'
import { useDebugStore } from '../stores/debug.js'
import { sessionApi } from '../api/index.js'

const WS_PROTOCOL = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
const WS_URL = `${WS_PROTOCOL}//${window.location.host}/ws/brainstorm`

let wsInstance = null
const status = ref('disconnected') // disconnected | connecting | connected

export function useWebSocket() {
  const sessionStore = useSessionStore()
  const agentsStore = useAgentsStore()
  const graphStore = useGraphStore()
  const debugStore = useDebugStore()

  /**
   * WebSocket 连接成功后，从 REST API 同步会话状态
   */
  async function syncAfterConnect() {
    const result = await sessionStore.syncSessionState(sessionApi)
    if (result.synced) {
      console.log('[WS] 会话状态已同步:', result.state.phase, result.state.status)
    }
  }

  function connect() {
    if (wsInstance && wsInstance.readyState === WebSocket.OPEN) return

    status.value = 'connecting'
    wsInstance = new WebSocket(WS_URL)

    wsInstance.onopen = async () => {
      status.value = 'connected'
      console.log('[WS] Connected')
      // 初始连接后同步会话状态
      await syncAfterConnect()
    }

    wsInstance.onclose = () => {
      status.value = 'disconnected'
      console.log('[WS] Disconnected, retrying in 3s...')
      setTimeout(() => {
        connect()
        // 注意：不在此处调用 syncAfterConnect，因为 connect() 只是创建 WS 对象，
        // 真正的同步会在 onopen 中执行，避免重复和时序问题
      }, 3000)
    }

    wsInstance.onerror = (e) => {
      console.error('[WS] Error', e)
      status.value = 'disconnected'
    }

    wsInstance.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data)
        handleMessage(msg)
      } catch (e) {
        console.error('[WS] Parse error', e)
      }
    }
  }

  function handleMessage(msg) {
    switch (msg.type) {
      case 'connected':
        console.log('[WS] Server:', msg.data.message)
        break

      case 'agent_action':
        handleAgentAction(msg.data)
        break

      case 'graph_update':
        handleGraphUpdate(msg.data)
        break

      case 'round_start':
        sessionStore.setRound(msg.data.round)
        sessionStore.setMode(msg.data.mode)
        sessionStore.addBubble({
          type: 'system',
          content: `第 ${msg.data.round} 轮开始（${msg.data.mode === 'divergence' ? '发散轮' : '标准轮'}）`,
          round: msg.data.round,
          timestamp: new Date().toISOString()
        })
        break

      case 'round_end':
        if (msg.data.adopted_conclusion) {
          sessionStore.addBubble({
            type: 'system',
            content: `✅ 本轮采纳结论：${msg.data.adopted_conclusion}`,
            round: msg.data.round,
            timestamp: new Date().toISOString()
          })
        }
        graphStore.loadGraph()
        break

      case 'session_done':
        sessionStore.setStatus('done')
        sessionStore.addBubble({
          type: 'system',
          content: `🎉 头脑风暴完成！共 ${msg.data.total_rounds} 轮`,
          round: msg.data.total_rounds,
          timestamp: new Date().toISOString()
        })
        break

      case 'error':
        console.error('[WS] Backend error:', msg.data.message)
        debugStore.setWaiting(false, '', '')
        sessionStore.addBubble({
          type: 'error',
          content: `❌ 错误：${msg.data.message}`,
          timestamp: new Date().toISOString()
        })
        break

      case 'phase_change':
        sessionStore.setPhase(msg.data.phase)
        {
          const phaseLabels = {
            divergence: '发散轮',
            convergence: '标准轮',
            done: '完成'
          }
          sessionStore.addBubble({
            type: 'system',
            content: `进入${phaseLabels[msg.data.phase] || msg.data.phase}阶段`,
            timestamp: new Date().toISOString()
          })
        }
        break

      case 'macro_round_start':
        sessionStore.setMacroIndex(msg.data.macro_index)
        sessionStore.setCurrentTopic(msg.data.topic)
        sessionStore.setMicroRound(0)
        sessionStore.addBubble({
          type: 'system',
          content: `开始讨论论点 #${msg.data.macro_index + 1}：${msg.data.topic}`,
          timestamp: new Date().toISOString()
        })
        break

      case 'micro_round_start':
        sessionStore.setMicroRound(msg.data.micro_round)
        break

      case 'host_decision':
        sessionStore.addHostDecision(msg.data)
        sessionStore.addBubble({
          type: 'host_decision',
          content: msg.data.reason,
          action: msg.data.action,
          continue_agents: msg.data.continue_agents,
          timestamp: new Date().toISOString()
        })
        break

      case 'vote_result':
        sessionStore.addBubble({
          type: 'vote_result',
          content: `论点投票完成`,
          topic_id: msg.data.topic_id,
          votes_summary: msg.data.votes_summary,
          timestamp: new Date().toISOString()
        })
        break

      case 'node_created':
        // 增量更新图谱 store
        graphStore.addNode({
          id: msg.data.node_id,
          label: msg.data.label,
          type: msg.data.node_type || (msg.data.created_by === 'host' ? 'subtopic' : 'conclusion'),
          description: msg.data.description || msg.data.label,
          parent_ids: msg.data.parent_ids || [],
          eval_scores: msg.data.eval_scores || {},
          is_discarded: msg.data.is_discarded || false,
          host_quotes: msg.data.host_quotes || [],
          raw_quotes: msg.data.raw_quotes || [],
          eval_status: msg.data.eval_status || null,
          eval_completed_at: msg.data.eval_completed_at || null,
          children_ids: msg.data.children_ids || [],
          votes: msg.data.votes || null,
          vote_score: msg.data.vote_score,
          created_by: msg.data.created_by || null,
        })
        // 为每个 parent_id 添加边
        if (msg.data.parent_ids && msg.data.parent_ids.length > 0) {
          const newEdges = msg.data.parent_ids.map(pid => ({
            source: pid,
            target: msg.data.node_id,
            relation: 'has_subtopic'
          }))
          graphStore.addEdges(newEdges)
        }
        // 添加系统气泡
        sessionStore.addBubble({
          type: 'system',
          content: `${msg.data.created_by === 'host' ? '主持人' : 'Agent'}提炼节点: ${msg.data.label}`,
          timestamp: new Date().toISOString()
        })
        break

      case 'node_evaluated':
        {
          const idx = graphStore.nodes.findIndex(n => n.id === msg.data.node_id)
          if (idx !== -1) {
            graphStore.nodes.splice(idx, 1, {
              ...graphStore.nodes[idx],
              eval_scores: msg.data.eval_scores || {},
              is_discarded: msg.data.is_discarded || false,
              eval_status: msg.data.eval_status || 'completed',
              eval_completed_at: msg.data.eval_completed_at || null
            })
          }
        }
        break

      case 'node_merged':
        {
          const idx = graphStore.nodes.findIndex(n => n.id === msg.data.node_id)
          if (idx !== -1) {
            graphStore.nodes.splice(idx, 1, {
              ...graphStore.nodes[idx],
              label: msg.data.label,
              original_content: msg.data.original_content,
              agent_abstractions: msg.data.agent_abstractions || [],
            })
          }
          sessionStore.addBubble({
            type: 'system',
            content: `主持人完成可复用性提炼：${msg.data.label}${msg.data.reason ? '（' + msg.data.reason + '）' : ''}`,
            timestamp: new Date().toISOString()
          })
        }
        break

      case 'host_extracting':
        sessionStore.addBubble({
          type: 'host_extracting',
          content: msg.data.message || '主持人正在分析发言并提炼观点...',
          timestamp: new Date().toISOString()
        })
        break

      case 'host_extract_done':
        {
          const arr = sessionStore.bubbles
          let idx = -1
          for (let i = arr.length - 1; i >= 0; i--) {
            if (arr[i].type === 'host_extracting') { idx = i; break }
          }
          if (idx !== -1) {
            arr[idx].type = 'host_extract_done'
            arr[idx].content = `主持人提炼完成，本轮共提取 ${msg.data.node_count || 0} 个观点节点`
          }
        }
        break

      case 'session_complete':
        debugStore.setWaiting(false, '', '')
        sessionStore.setVerdicts(msg.data.final_verdicts || [])
        sessionStore.setPhase('done')
        sessionStore.setStatus('done')
        sessionStore.addBubble({
          type: 'system',
          content: `头脑风暴完成！${msg.data.summary || ''}`,
          timestamp: new Date().toISOString()
        })
        break

      case 'topics_review':
        sessionStore.reviewTopics = msg.data.topics || []
        sessionStore.showTopicReview = true
        sessionStore.addBubble({
          type: 'system',
          content: msg.data.message || '发散轮已完成，请审查论点',
          timestamp: new Date().toISOString()
        })
        break

      case 'llm_call':
        debugStore.addLlmCall(msg.data)
        // 累计 token 统计
        if (msg.data && msg.data.token_usage) {
          sessionStore.addTokenStats(msg.data.token_usage)
        }
        break

      case 'debug_step_pause':
        debugStore.setWaiting(true, msg.data.label || '', msg.data.phase || '')
        sessionStore.addBubble({
          type: 'system',
          content: `调试暂停于 ${msg.data.label || '未知节点'}，请点击“下一步”继续`,
          timestamp: new Date().toISOString()
        })
        break

      case 'debug_step_resume':
        debugStore.setWaiting(false, '', '')
        break
    }
  }

  function handleAgentAction(data) {
    console.log('[WS] Agent action received:', data)  // 添加这行
    console.log('[WS] thinking field:', data.thinking)  // 添加这行
    // 更新Agent状态
    const statusMap = { speak: 'speaking', think: 'thinking', vote: 'voting' }
    agentsStore.updateAgentStatus(data.agent_id, statusMap[data.action] || 'idle')

    // 添加气泡，支持 thinking 字段
    sessionStore.addBubble({
      type: 'agent',
      action: data.action,
      agent_id: data.agent_id,
      agent_name: data.agent_name,
      avatar: data.avatar,
      content: data.content,
      thinking: data.thinking || '',  // 新增 thinking 字段
      round: data.round,
      timestamp: data.timestamp
    })

    // 短暂后恢复idle
    setTimeout(() => agentsStore.updateAgentStatus(data.agent_id, 'idle'), 2000)
  }

  function handleGraphUpdate(data) {
    graphStore.updateGraph(data)
    graphStore.setGraphData(data)
  }

  function send(msg) {
    if (wsInstance && wsInstance.readyState === WebSocket.OPEN) {
      wsInstance.send(JSON.stringify(msg))
    }
  }

  return { status, connect, send }
}
