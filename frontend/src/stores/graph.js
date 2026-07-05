import { defineStore } from 'pinia'
import { ref } from 'vue'
import { configApi } from '../api/index.js'
import { createLogger } from '../utils/logger'

const logger = createLogger('Graph')

export const useGraphStore = defineStore('graph', () => {
  const nodes = ref([])
  const edges = ref([])
  const newNodeIds = ref([])  // 最近新增的节点ID（用于高亮）
  const newEdgeIds = ref([])

  function updateGraph(data) {
    nodes.value = data.nodes || []
    edges.value = data.edges || []
    // 记录新增节点
    newNodeIds.value = (data.new_nodes || []).map(n => n.id)
    newEdgeIds.value = (data.new_edges || []).map(e => `${e.source}-${e.target}`)
    // 1.5秒后清除高亮标记
    setTimeout(() => {
      newNodeIds.value = []
      newEdgeIds.value = []
    }, 1500)
  }

  function addNode(node) {
    // 避免重复添加
    if (!nodes.value.find(n => n.id === node.id)) {
      nodes.value.push(node)
      newNodeIds.value.push(node.id)
      // 自动清除高亮（1.5秒后）
      setTimeout(() => {
        newNodeIds.value = newNodeIds.value.filter(id => id !== node.id)
      }, 1500)
    }
  }

  function addEdges(edgeList) {
    edgeList.forEach(edge => {
      if (!edges.value.find(e => e.source === edge.source && e.target === edge.target)) {
        edges.value.push(edge)
        if (edge.id) {
          newEdgeIds.value.push(edge.id)
        }
      }
    })
  }

  async function loadGraph() {
    try {
      const res = await configApi.getGraph()
      const data = res.data
      // 清空现有数据
      nodes.value = []
      edges.value = []
      // 加载节点
      if (data.nodes) {
        data.nodes.forEach(n => {
          nodes.value.push({
            id: n.id,
            label: n.label,
            type: n.type || 'subtopic',
            description: n.description || n.label,
            parent_ids: n.parent_ids || [],
            votes: n.votes || null,
            eval_scores: n.eval_scores || {},
            is_discarded: n.is_discarded || false,
            host_quotes: n.host_quotes || [],
            raw_quotes: n.raw_quotes || [],
            eval_status: n.eval_status || null,
            eval_completed_at: n.eval_completed_at || null,
            children_ids: n.children_ids || [],
            semantic_hash: n.semantic_hash || null,
            duplicate_of: n.duplicate_of || null,
            original_content: n.original_content || null,
            agent_abstractions: n.agent_abstractions || [],
            created_at: n.created_at || null,
            created_by: n.created_by || null,
            status: n.status || null,
            content_type: n.content_type || null,
            vote_score: n.vote_score,
          })
        })
      }
      // 加载边
      if (data.edges) {
        data.edges.forEach(e => {
          edges.value.push(e)
        })
      }
    } catch (err) {
      logger.warn('加载知识图谱失败:', err)
    }
  }

  function reset() {
    nodes.value = []
    edges.value = []
    newNodeIds.value = []
    newEdgeIds.value = []
  }

  const graphData = ref({ nodes: [], edges: [] })

  function setGraphData(data) {
    graphData.value = {
      nodes: (data.nodes || []).map(n => ({
        id: n.id,
        data: { label: n.label, type: n.type, description: n.description, votes: n.votes }
      })),
      edges: (data.edges || []).map(e => ({
        source: e.source,
        target: e.target,
        id: `${e.source}-${e.target}`
      }))
    }
  }

  return {
    nodes, edges, newNodeIds, newEdgeIds, graphData,
    updateGraph, reset, setGraphData, addNode, addEdges, loadGraph
  }
})
