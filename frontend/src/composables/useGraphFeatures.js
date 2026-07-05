import { ref, computed, watch, onMounted, onUnmounted, nextTick } from 'vue'
import { useGraphStore } from '../stores/graph.js'
import { useSessionStore } from '../stores/session.js'
import { useDebugStore } from '../stores/debug.js'
import { configApi, dimensionApi } from '../api/index.js'
import { createLogger } from '@/utils/logger'

const logger = createLogger('useGraphFeatures')

const NODE_COLORS = {
  topic: '#4f9cf9',
  subtopic: '#52c41a',
  conclusion: '#fa8c16'
}

export function useGraphFeatures() {
  const graphStore = useGraphStore()
  const sessionStore = useSessionStore()
  const debugStore = useDebugStore()

  const containerRef = ref(null)
  const selectedNode = ref(null)
  const viewMode = ref('graph')
  const fileInputRef = ref(null)
  let graphInstance = null
  let isMounted = false

  // Score state
  const showScoreDialog = ref(false)
  const scoreResult = ref(null)
  const scoringLoading = ref(false)
  const scoreSessionPhase = ref('idle')
  const scoreSessionStatus = ref('idle')

  // Threshold state
  const showThresholdDialog = ref(false)
  const thresholdConfig = ref({})
  const evalTOverall = ref(3.0)

  const hasGraphNodes = computed(() => graphStore.nodes.length > 0)

  const hasScoredNodes = computed(() => {
    return graphStore.nodes.some(n =>
      n.eval_scores &&
      n.eval_scores.dimension_averages &&
      Object.keys(n.eval_scores.dimension_averages).length > 0
    )
  })

  const sessionBusy = computed(() =>
    sessionStore.status === 'running' || sessionStore.status === 'paused'
  )

  const scoringBusy = computed(() => sessionStore.status === 'running' && !debugStore.waitingStep)

  const canScoreGraph = computed(() => {
    return !scoringBusy.value && !scoringLoading.value && hasGraphNodes.value
  })

  const canEditThreshold = computed(() => {
    return !scoringBusy.value && hasScoredNodes.value
  })

  const sessionDone = computed(() => sessionStore.status === 'done')

  function checkNodePassThreshold(node) {
    if (!node.eval_scores || !node.eval_scores.dimension_averages) {
      return true
    }

    const dimAverages = node.eval_scores.dimension_averages
    const thresholds = thresholdConfig.value

    let allPassed = true
    let sumForOverall = 0
    let countForOverall = 0

    for (const [dimKey, threshold] of Object.entries(thresholds)) {
      if (dimAverages[dimKey] === undefined || dimAverages[dimKey] === null) {
        continue
      }
      if (dimAverages[dimKey] < threshold) {
        allPassed = false
      }
      sumForOverall += dimAverages[dimKey]
      countForOverall++
    }

    const overallAverage = countForOverall > 0 ? sumForOverall / countForOverall : 0
    return allPassed && overallAverage >= evalTOverall.value
  }

  function getNodeColor(node) {
    if (node.created_by === 'host') return '#4f9cf9'
    if (node.is_discarded) return '#ff4d4f'
    if (node.type === 'topic') return '#4f9cf9'

    const hasEvalScores = node.eval_scores && Object.keys(node.eval_scores).length > 0
    if (!hasEvalScores) return '#fadb14'

    if (Object.keys(thresholdConfig.value).length > 0) {
      const passed = checkNodePassThreshold(node)
      return passed ? '#52c41a' : '#ff4d4f'
    }

    return '#52c41a'
  }

  function handleNodeSelect(node) {
    selectedNode.value = node
  }

  async function initGraph() {
    if (!containerRef.value) return
    try {
      const { Graph } = await import('@antv/g6')

      if (!isMounted || !containerRef.value) {
        return
      }

      graphInstance = new Graph({
        container: containerRef.value,
        autoFit: { type: 'view', padding: 60 },
        layout: {
          type: 'radial',
          center: [0, 0],
          nodeSize: 30,
          linkDistance: 120,
          preventOverlap: true,
          strictRadial: false,
        },
        node: {
          type: 'circle',
          style: {
            size: (d) => {
              const baseSize = 28
              const type = d.data?.type
              if (type === 'topic') return baseSize + 6
              if (type === 'subtopic') return baseSize + 2
              return baseSize
            },
            fill: (d) => {
              const node = graphStore.nodes.find(n => n.id === d.id)
              if (node) return getNodeColor(node)
              return NODE_COLORS[d.data?.type] || '#4f9cf9'
            },
            stroke: '#e2e6ec',
            lineWidth: 2,
            labelText: (d) => {
              const label = d.data?.label || ''
              return label.length > 10 ? label.slice(0, 10) + '\u2026' : label
            },
            labelFill: '#1a202c',
            labelFontSize: 11,
            labelPlacement: 'bottom',
          },
        },
        edge: {
          type: 'quadratic',
          style: { stroke: '#c9cdd6', lineWidth: 1.5, endArrow: true },
        },
        behaviors: ['drag-canvas', 'zoom-canvas', 'drag-element'],
        background: '#f7f8fa',
        transforms: ['process-parallel-edges'],
      })

      graphInstance.on('node:click', (e) => {
        const nodeId = e.target?.id || e.itemId
        const nodeData = graphStore.nodes.find(n => n.id === nodeId)
        if (nodeData) {
          selectedNode.value = nodeData
        }
      })

      await graphInstance.render()
    } catch (err) {
      logger.error('Init failed:', err)
    }
  }

  async function updateGraph(data) {
    if (!graphInstance || !isMounted) return
    try {
      const g6Data = {
        nodes: (data.nodes || []).map(n => ({
          id: n.id,
          data: {
            label: n.label, type: n.type, description: n.description,
            votes: n.votes, eval_scores: n.eval_scores, is_discarded: n.is_discarded,
          }
        })),
        edges: (data.edges || []).map(e => ({
          source: e.source, target: e.target, id: `${e.source}-${e.target}`,
        }))
      }
      await graphInstance.setData(g6Data)
      await graphInstance.render()

      const newIds = graphStore.newNodeIds
      if (newIds.length > 0) {
        for (const id of newIds) {
          try {
            graphInstance.setElementState(id, 'selected', true)
            setTimeout(() => {
              graphInstance?.setElementState(id, 'selected', false)
            }, 1500)
          } catch (e) { /* node may not be rendered yet */ }
        }
      }
    } catch (err) {
      logger.error('Update failed:', err)
    }
  }

  // Watchers
  watch(
    () => ({ nodes: graphStore.nodes, edges: graphStore.edges }),
    (newVal) => updateGraph(newVal),
    { deep: true }
  )

  watch(viewMode, async (newMode) => {
    if (!isMounted) return
    if (newMode === 'graph' && graphInstance) {
      await nextTick()
      if (!isMounted) return
      await new Promise(r => setTimeout(r, 300))
      if (!isMounted) return
      try {
        await graphInstance.destroy()
        graphInstance = null
        await initGraph()
        if (isMounted && graphStore.nodes.length > 0) {
          await updateGraph({ nodes: graphStore.nodes, edges: graphStore.edges })
        }
      } catch (e) {
        logger.error('Re-initialization failed:', e)
      }
    }
  })

  watch(
    () => sessionStore.sessionId,
    async (newId) => {
      if (!isMounted) return
      if (newId) {
        await graphStore.loadGraph()
      } else {
        graphStore.reset()
      }
    }
  )

  onMounted(async () => {
    isMounted = true
    if (sessionStore.sessionId) {
      await graphStore.loadGraph()
    }
    await initGraph()
    if (graphStore.nodes.length > 0) {
      await updateGraph({ nodes: graphStore.nodes, edges: graphStore.edges })
    }
  })

  onUnmounted(() => {
    isMounted = false
    graphInstance?.destroy()
    graphInstance = null
  })

  // Tree nodes computed
  const treeNodes = computed(() => {
    const nodes = graphStore.nodes
    const edges = graphStore.edges
    const newNodeIds = graphStore.newNodeIds
    if (nodes.length === 0) return []

    const nodeMap = {}
    nodes.forEach(n => {
      nodeMap[n.id] = { ...n, children: [], isNew: newNodeIds.includes(n.id) }
    })

    const childIds = new Set()
    edges.forEach(e => {
      if (nodeMap[e.source] && nodeMap[e.target]) {
        nodeMap[e.source].children.push(nodeMap[e.target])
        childIds.add(e.target)
      }
    })

    return nodes.filter(n => !childIds.has(n.id)).map(n => nodeMap[n.id])
  })

  // ── Export / Import ──

  async function handleExportGraph() {
    try {
      const res = await configApi.getGraph()
      const data = res.data
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      const ts = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)
      a.href = url
      a.download = `knowledge_graph_${ts}.json`
      document.body.appendChild(a)
      a.click()
      URL.revokeObjectURL(url)
      a.remove()
    } catch (e) {
      logger.error('Export graph failed:', e)
      alert('导出图谱失败: ' + (e.message || e))
    }
  }

  function handleFileSelected(event) {
    const file = event.target.files?.[0]
    if (!file) return
    event.target.value = ''

    const confirmed = window.confirm(
      '知识图谱加载后会直接覆盖当前会话的所有数据。' +
      '加载完成后，当前会话将被终止，无法继续进行发散轮或标准轮操作，' +
      '您需要重新输入主题来开启新的头脑风暴会话。\n\n是否确认加载？'
    )
    if (!confirmed) return
    doImportGraph(file)
  }

  async function doImportGraph(file) {
    try {
      const result = await configApi.importGraph(file)
      alert(result.message || '知识图谱加载成功')
      sessionStore.reset()
      await graphStore.loadGraph()
      if (graphInstance) {
        await updateGraph({ nodes: graphStore.nodes, edges: graphStore.edges })
      }
    } catch (e) {
      logger.error('Import graph failed:', e)
      alert('加载图谱失败: ' + (e.message || e))
    }
  }

  // ── Threshold ──

  function extractDimensionsFromGraph() {
    const nodes = graphStore.nodes
    const dimensions = new Set()

    nodes.forEach(node => {
      if (node.eval_scores && node.eval_scores.dimension_averages) {
        Object.keys(node.eval_scores.dimension_averages).forEach(dim => {
          dimensions.add(dim)
        })
      }
    })

    if (dimensions.size === 0) {
      alert('当前知识图谱中没有任何节点被评分过，无法配置评分阈值。需要先完成标准轮（收敛阶段）评估。')
      return false
    }

    const newConfig = {}
    dimensions.forEach(dim => {
      newConfig[dim] = 2.0
    })
    thresholdConfig.value = newConfig
    return true
  }

  async function openThresholdDialog() {
    const hasDimensions = extractDimensionsFromGraph()
    if (!hasDimensions) return

    try {
      const resp = await dimensionApi.get()
      const dimensions = resp.data.dimensions || []
      dimensions.forEach(dim => {
        if (thresholdConfig.value[dim.key] !== undefined) {
          thresholdConfig.value[dim.key] = dim.threshold
        }
      })
    } catch (e) {
      logger.warn('加载维度配置失败，使用默认值:', e)
    }

    showThresholdDialog.value = true
  }

  function handleThresholdSave(thresholds, overallThreshold) {
    thresholdConfig.value = thresholds
    evalTOverall.value = overallThreshold
    if (graphInstance && graphStore.nodes.length > 0) {
      ;(async () => {
        try {
          await graphInstance.destroy()
          graphInstance = null
          await initGraph()
          await updateGraph({ nodes: graphStore.nodes, edges: graphStore.edges })
        } catch (e) {
          logger.error('Threshold re-render failed:', e)
        }
      })()
    }
  }

  // ── Score ──

  async function handleScoreGraph() {
    if (scoringLoading.value) return
    scoringLoading.value = true
    try {
      const resp = await configApi.scoreGraph()
      scoreResult.value = resp.data
      scoreSessionPhase.value = resp.data.session_phase || 'idle'
      scoreSessionStatus.value = resp.data.session_status || 'idle'
      showScoreDialog.value = true
    } catch (e) {
      logger.error('Graph scoring failed:', e)
      const msg = e?.response?.data?.detail || e.message || '未知错误'
      alert('图谱评分失败: ' + msg)
    } finally {
      scoringLoading.value = false
    }
  }

  return {
    containerRef,
    selectedNode,
    viewMode,
    fileInputRef,
    showScoreDialog,
    scoreResult,
    scoringLoading,
    scoreSessionPhase,
    scoreSessionStatus,
    showThresholdDialog,
    thresholdConfig,
    evalTOverall,
    hasGraphNodes,
    hasScoredNodes,
    sessionBusy,
    scoringBusy,
    canScoreGraph,
    canEditThreshold,
    sessionDone,
    treeNodes,
    handleNodeSelect,
    handleExportGraph,
    handleFileSelected,
    openThresholdDialog,
    handleThresholdSave,
    handleScoreGraph,
  }
}
