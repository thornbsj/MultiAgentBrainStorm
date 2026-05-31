<template>
  <div class="graph-panel">
    <div class="panel-header">
      <span class="panel-title">知识图谱</span>
      <div class="graph-legend">
        <span class="legend-item"><span class="legend-dot topic"></span>主题</span>
        <span class="legend-item"><span class="legend-dot conclusion"></span>结论</span>
        <span class="legend-sep">|</span>
        <span class="legend-item"><span class="legend-dot pending"></span>待审批</span>
        <span class="legend-item"><span class="legend-dot approved"></span>通过</span>
        <span class="legend-item"><span class="legend-dot rejected"></span>舍弃</span>
      </div>
      <div class="view-toggle">
        <button 
          :class="['toggle-btn', { active: viewMode === 'graph' }]" 
          @click="viewMode = 'graph'"
          title="图视图"
        >📊 图</button>
        <button 
          :class="['toggle-btn', { active: viewMode === 'tree' }]" 
          @click="viewMode = 'tree'"
          title="树状列表视图"
        >🌳 树</button>
      </div>
    </div>

    <!-- 图视图 -->
    <div v-show="viewMode === 'graph'" class="graph-container" ref="containerRef">
    </div>

    <!-- 树状列表视图 -->
    <div v-show="viewMode === 'tree'" class="tree-container">
      <div v-if="treeNodes.length === 0" class="tree-empty">暂无图谱数据</div>
      <div v-else class="tree-list">
        <TreeNode 
          v-for="node in treeNodes" 
          :key="node.id"
          :node="node"
          :children="node.children"
          :selected-node="selectedNode"
          @select="selectedNode = $event"
        />
      </div>
    </div>

    <!-- 节点详情弹窗（仅在下钻模式下显示） -->
    <Transition name="fade">
      <div v-if="drillDown && selectedNode" class="node-detail">
        <div class="detail-header">
          <span class="detail-type-badge" :class="selectedNode.type">{{ typeLabel(selectedNode.type) }}</span>
          <button class="detail-close" @click="selectedNode = null">✕</button>
        </div>
        <div class="detail-label">{{ selectedNode.label }}</div>
        <div v-if="selectedNode.description" class="detail-desc">{{ selectedNode.description }}</div>

        <!-- 审批状态 -->
        <div v-if="selectedNode.eval_status" class="detail-section">
          <div class="detail-section-label">评估状态</div>
          <div class="detail-status-row">
            <span class="detail-status-badge" :class="selectedNode.eval_status">{{ selectedNode.eval_status }}</span>
            <span v-if="selectedNode.eval_completed_at" class="detail-time">{{ formatTime(selectedNode.eval_completed_at) }}</span>
          </div>
        </div>

        <!-- 投票信息 -->
        <div v-if="selectedNode.votes !== null && selectedNode.votes !== undefined" class="detail-section">
          <div class="detail-section-label">投票信息</div>
          <div class="detail-votes">🗳️ 获得 {{ selectedNode.votes }} 票</div>
        </div>

        <!-- 评估分数 -->
        <div v-if="selectedNode.eval_scores && Object.keys(selectedNode.eval_scores).length > 0" class="detail-section">
          <div class="detail-section-label">评估分数</div>

          <!-- 总体评分 -->
          <div v-if="selectedNode.eval_scores.overall !== undefined" class="detail-score-row">
            <span class="detail-score-label">总体</span>
            <span class="detail-score-value highlight">{{ selectedNode.eval_scores.overall }}</span>
          </div>

          <!-- 维度平均分 -->
          <div v-if="selectedNode.eval_scores.dimension_averages" class="detail-dimension-scores">
            <div 
              v-for="(score, dim) in selectedNode.eval_scores.dimension_averages" 
              :key="dim" 
              class="detail-score-row"
            >
              <span class="detail-score-label">{{ dimensionLabel(dim) }}</span>
              <span class="detail-score-value">{{ score }}</span>
            </div>
          </div>

          <!-- 各Agent评分 -->
          <div v-if="selectedNode.eval_scores.per_agent" class="detail-per-agent">
            <div class="detail-sub-label">各Agent评分</div>
            <div v-for="(agentData, agentId) in selectedNode.eval_scores.per_agent" :key="agentId" class="detail-agent-block">
              <div class="detail-agent-name">{{ agentId }}</div>
              <div 
                v-for="(sd, dim) in agentData" 
                :key="dim" 
                class="detail-agent-score-row"
              >
                <span class="detail-agent-dim">{{ dimensionLabel(dim) }}</span>
                <span class="detail-agent-score-val">{{ sd.score }}</span>
                <span v-if="sd.comment" class="detail-agent-comment" :title="sd.comment">{{ sd.comment }}</span>
              </div>
            </div>
          </div>
        </div>

        <!-- 原始引用 -->
        <div v-if="selectedNode.raw_quotes && selectedNode.raw_quotes.length > 0" class="detail-section">
          <div class="detail-section-label">原始引用 ({{ selectedNode.raw_quotes.length }})</div>
          <div v-for="(q, i) in selectedNode.raw_quotes" :key="i" class="detail-quote">
            <div class="detail-quote-header">
              <span class="detail-quote-agent">{{ q.agent_id }}</span>
              <span v-if="q.turn_id" class="detail-quote-turn">{{ q.turn_id }}</span>
            </div>
            <div class="detail-quote-content">{{ q.quote }}</div>
          </div>
        </div>

        <!-- 主持人引用 -->
        <div v-if="selectedNode.host_quotes && selectedNode.host_quotes.length > 0" class="detail-section">
          <div class="detail-section-label">主持人引用 ({{ selectedNode.host_quotes.length }})</div>
          <div v-for="(q, i) in selectedNode.host_quotes" :key="i" class="detail-quote">
            <div class="detail-quote-header">
              <span class="detail-quote-agent">{{ q.agent_id }}</span>
              <span v-if="q.turn_id" class="detail-quote-turn">{{ q.turn_id }}</span>
            </div>
            <div class="detail-quote-content">{{ q.quote }}</div>
          </div>
        </div>

        <!-- Agent 抽象 -->
        <div v-if="selectedNode.agent_abstractions && selectedNode.agent_abstractions.length > 0" class="detail-section">
          <div class="detail-section-label">Agent抽象</div>
          <div v-for="(ab, i) in selectedNode.agent_abstractions" :key="i" class="detail-abstraction">{{ ab }}</div>
        </div>

        <!-- 废弃标记 -->
        <div v-if="selectedNode.is_discarded" class="detail-section">
          <div class="detail-section-label">标记</div>
          <span class="detail-discarded">已废弃</span>
        </div>
      </div>
    </Transition>
  </div>
</template>

<script setup>
import { ref, watch, onMounted, onUnmounted, computed, nextTick } from 'vue'
import { useGraphStore } from '../stores/graph.js'
import { useSessionStore } from '../stores/session.js'
import TreeNode from './TreeNode.vue'

const props = defineProps({
  // 是否启用节点下钻（点击节点显示详情），默认启用
  drillDown: {
    type: Boolean,
    default: true
  }
})

const graphStore = useGraphStore()
const sessionStore = useSessionStore()
const containerRef = ref(null)
const selectedNode = ref(null)
const viewMode = ref('graph') // 'graph' | 'tree'
let graphInstance = null

function getNodeColor(node) {
  // 主持人创建的节点始终是蓝色
  if (node.created_by === 'host') return '#4f9cf9'

  // 主题节点（用户输入的根主题）始终是蓝色
  if (node.type === 'topic') return '#4f9cf9'
  
  // 判断节点是否被评分
  const hasEvalScores = node.eval_scores && Object.keys(node.eval_scores).length > 0
  
  if (!hasEvalScores) {
    // 未被打分：黄色
    return '#fadb14'
  }
  
  // 已被打分
  if (node.is_discarded) {
    // 被舍弃：红色
    return '#ff4d4f'
  }
  
  // 通过审批：绿色
  return '#52c41a'
}

const NODE_COLORS = {
  topic: '#4f9cf9',
  subtopic: '#52c41a',
  conclusion: '#fa8c16'
}

function typeLabel(type) {
  return { topic: '主题', subtopic: '子主题', conclusion: '结论' }[type] || type
}

function dimensionLabel(dimension) {
  const labels = {
    novelty: '新颖性',
    impact: '影响力',
    feasibility: '可行性',
    reuse: '复用性'
  }
  return labels[dimension] || dimension
}

function formatTime(timestamp) {
  if (!timestamp) return ''
  return new Date(timestamp).toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit'
  })
}

function escapeHtml(str) {
  return String(str).replace(/[&<>"']/g, s => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[s]))
}

async function initGraph() {
  if (!containerRef.value) {
    console.error('[GraphPanel] initGraph: containerRef is null')
    return
  }
  console.log('[GraphPanel] initGraph: container size:', containerRef.value.offsetWidth, 'x', containerRef.value.offsetHeight)
  try {
    const { Graph } = await import('@antv/g6')

    graphInstance = new Graph({
      container: containerRef.value,
      autoFit: {
        type: 'view',
        padding: 60,
      },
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
            // 根据节点类型动态调整大小，避免单节点时过大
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
            return label.length > 10 ? label.slice(0, 10) + '…' : label
          },
          labelFill: '#1a202c',
          labelFontSize: 11,
          labelPlacement: 'bottom',
        },
      },
      edge: {
        type: 'quadratic',
        style: {
          stroke: '#c9cdd6',
          lineWidth: 1.5,
          endArrow: true,
        },
      },
      behaviors: ['drag-canvas', 'zoom-canvas', 'drag-element'],
      background: '#f7f8fa',
      transforms: ['process-parallel-edges'],
      plugins: [
        {
          key: 'default-tooltip',
          type: 'tooltip',
          trigger: 'hover',
          position: 'top-right',
          offset: [10, 10],
          enterable: false,
          onOpenChange: () => {},
          getContent: async (event, items) => {
            const item = items?.[0]
            if (!item) return ''
            const label = item.data?.label || ''
            return `<div style="max-width:360px;padding:6px 10px;background:#1a202c;color:#fff;border-radius:6px;font-size:12px;line-height:1.5;white-space:pre-wrap;word-break:break-word;box-shadow:0 4px 12px rgba(0,0,0,0.15);">${escapeHtml(label)}</div>`
          },
        },
      ],
    })

    graphInstance.on('node:click', (e) => {
      if (!props.drillDown) return
      const nodeId = e.target?.id || e.itemId
      const nodeData = graphStore.nodes.find(n => n.id === nodeId)
      if (nodeData) {
        selectedNode.value = nodeData
      }
    })

    await graphInstance.render()
  } catch (err) {
    console.error('[GraphPanel] Init failed:', err)
  }
}

async function updateGraph(data) {
  if (!graphInstance) {
    console.warn('[GraphPanel] updateGraph: graphInstance is null')
    return
  }
  console.log('[GraphPanel] updateGraph: nodes=', data.nodes?.length || 0, 'edges=', data.edges?.length || 0)
  try {
    const g6Data = {
      nodes: (data.nodes || []).map(n => ({
        id: n.id,
        data: {
          label: n.label,
          type: n.type,
          description: n.description,
          votes: n.votes,
          eval_scores: n.eval_scores,
          is_discarded: n.is_discarded,
        }
      })),
      edges: (data.edges || []).map(e => ({
        source: e.source,
        target: e.target,
        id: `${e.source}-${e.target}`,
      }))
    }
    await graphInstance.setData(g6Data)
    await graphInstance.render()

    // 高亮新增节点
    const newIds = graphStore.newNodeIds
    if (newIds.length > 0) {
      for (const id of newIds) {
        try {
          graphInstance.setElementState(id, 'selected', true)
          setTimeout(() => {
            graphInstance?.setElementState(id, 'selected', false)
          }, 1500)
        } catch (e) { /* 节点可能尚未渲染 */ }
      }
    }
  } catch (err) {
    console.error('[GraphPanel] Update failed:', err)
  }
}

// 监听图谱数据变化
watch(
  () => ({ nodes: graphStore.nodes, edges: graphStore.edges }),
  (newVal) => updateGraph(newVal),
  { deep: true }
)

// 监听视图模式切换，切换回图视图时重新渲染
watch(viewMode, async (newMode) => {
  console.log('[GraphPanel] viewMode changed to:', newMode)
  if (newMode === 'graph' && graphInstance) {
    console.log('[GraphPanel] Re-initializing graph after viewMode switch')
    // 等待 Vue 更新 DOM，让容器从 display:none 变为可见
    await nextTick()
    // 等待浏览器完成绘制
    await new Promise(r => setTimeout(r, 300))
    
    try {
      // 销毁旧实例并重新初始化
      console.log('[GraphPanel] Destroying old instance and re-initializing')
      await graphInstance.destroy()
      graphInstance = null
      await initGraph()
      
      // 重新填充数据
      if (graphStore.nodes.length > 0) {
        await updateGraph({ nodes: graphStore.nodes, edges: graphStore.edges })
      }
      console.log('[GraphPanel] Re-initialization completed')
    } catch (e) {
      console.error('[GraphPanel] Re-initialization failed:', e)
    }
  } else if (newMode === 'tree') {
    console.log('[GraphPanel] Switched to tree view')
  }
})

onMounted(async () => {
  // 如果有活跃的 session，加载已有图谱
  if (sessionStore.sessionId) {
    await graphStore.loadGraph()
  }
  await initGraph()
  // 初始化后填充已有数据（修复导航回退后图谱不显示的问题）
  if (graphStore.nodes.length > 0) {
    await updateGraph({ nodes: graphStore.nodes, edges: graphStore.edges })
  }
})

onUnmounted(() => {
  graphInstance?.destroy()
  graphInstance = null
})

// 监听 session 变化,切换时重新加载图谱
watch(
  () => sessionStore.sessionId,
  async (newId) => {
    if (newId) {
      await graphStore.loadGraph()
    } else {
      graphStore.reset()
    }
  }
)

watch(
  () => sessionStore.phase,
  () => {
    if (sessionStore.sessionId) {
      graphStore.loadGraph()
    }
  }
)

// 将图谱数据转换为树形结构
const treeNodes = computed(() => {
  const nodes = graphStore.nodes
  const edges = graphStore.edges
  const newNodeIds = graphStore.newNodeIds
  
  if (nodes.length === 0) return []
  
  // 构建节点映射
  const nodeMap = {}
  nodes.forEach(n => {
    nodeMap[n.id] = { 
      ...n, 
      children: [],
      isNew: newNodeIds.includes(n.id)
    }
  })
  
  // 构建父子关系
  const childIds = new Set()
  edges.forEach(e => {
    if (nodeMap[e.source] && nodeMap[e.target]) {
      nodeMap[e.source].children.push(nodeMap[e.target])
      childIds.add(e.target)
    }
  })
  
  // 找出根节点(没有父节点的节点)
  const rootNodes = nodes
    .filter(n => !childIds.has(n.id))
    .map(n => nodeMap[n.id])
  
  return rootNodes
})
</script>

<style scoped>
.graph-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  position: relative;
}

.panel-header {
  display: flex;
  align-items: center;
  padding: 10px 16px;
  border-bottom: 1px solid #e2e6ec;
  flex-shrink: 0;
  gap: 12px;
}

.panel-title {
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 1px;
  color: #8896ab;
}

.graph-legend {
  display: flex;
  gap: 12px;
  margin-left: auto;
}

.view-toggle {
  display: flex;
  gap: 4px;
  margin-left: 12px;
}

.toggle-btn {
  background: transparent;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  padding: 3px 10px;
  font-size: 11px;
  color: #8896ab;
  cursor: pointer;
  transition: all 0.2s;
}

.toggle-btn:hover {
  border-color: #4f9cf9;
  color: #4f9cf9;
}

.toggle-btn.active {
  background: #dbeafe;
  border-color: #4f9cf9;
  color: #4f9cf9;
}
.legend-item {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  color: #8896ab;
}
.legend-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
.legend-dot.topic { background: #4f9cf9; }
.legend-dot.conclusion { background: #fa8c16; }
.legend-dot.pending { background: #fadb14; }
.legend-dot.approved { background: #52c41a; }
.legend-dot.rejected { background: #ff4d4f; }
.legend-sep { color: #e2e6ec; font-size: 11px; }

.graph-container {
  flex: 1;
  overflow: hidden;
}

.tree-container {
  flex: 1;
  overflow-y: auto;
  padding: 12px 16px;
}

.tree-empty {
  text-align: center;
  color: #8896ab;
  padding: 40px 20px;
  font-size: 13px;
}

.tree-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

/* 节点详情弹窗 */
.node-detail {
  position: absolute;
  bottom: 16px;
  left: 16px;
  right: 16px;
  background: #edf0f4;
  border: 1px solid #e2e6ec;
  border-radius: 8px;
  padding: 14px;
  box-shadow: 0 4px 20px rgba(0,0,0,0.15);
}
.detail-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}
.detail-type-badge {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 4px;
}
.detail-type-badge.topic { background: #dbeafe; color: #4f9cf9; }
.detail-type-badge.conclusion { background: #fef3cd; color: #fa8c16; }
.detail-close {
  background: none;
  border: none;
  color: #8896ab;
  cursor: pointer;
  font-size: 14px;
  padding: 0;
}
.detail-label {
  font-size: 14px;
  font-weight: 600;
  color: #1a202c;
  margin-bottom: 6px;
}
.detail-desc {
  font-size: 12px;
  color: #5a6577;
  line-height: 1.5;
  margin-bottom: 6px;
}
.detail-votes {
  font-size: 12px;
  color: #fa8c16;
}

/* 弹窗动画 */
.fade-enter-active, .fade-leave-active { transition: opacity 0.2s, transform 0.2s; }
.fade-enter-from, .fade-leave-to { opacity: 0; transform: translateY(8px); }

/* 详情面板扩展样式 */
.detail-section {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid #e2e6ec;
}
.detail-section-label {
  font-size: 10px;
  font-weight: 600;
  color: #8896ab;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  margin-bottom: 6px;
}
.detail-sub-label {
  font-size: 10px;
  font-weight: 600;
  color: #8896ab;
  margin: 8px 0 6px 0;
}
.detail-status-row {
  display: flex;
  align-items: center;
  gap: 10px;
}
.detail-status-badge {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 4px;
  font-weight: 500;
}
.detail-status-badge.pending { background: #fef9c3; color: #fadb14; }
.detail-status-badge.completed { background: #d1fae5; color: #52c41a; }
.detail-time {
  font-size: 10px;
  color: #8896ab;
}
.detail-score-row {
  display: flex;
  align-items: center;
  padding: 3px 0;
  gap: 10px;
}
.detail-score-label {
  font-size: 11px;
  color: #8896ab;
  min-width: 50px;
}
.detail-score-value {
  font-size: 12px;
  color: #52c41a;
  font-weight: 600;
}
.detail-score-value.highlight {
  font-size: 16px;
  color: #4f9cf9;
  font-weight: 700;
}
.detail-per-agent {
  margin-top: 8px;
}
.detail-agent-block {
  margin-bottom: 8px;
  padding: 6px 8px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
}
.detail-agent-name {
  font-size: 11px;
  font-weight: 600;
  color: #4f9cf9;
  margin-bottom: 4px;
}
.detail-agent-score-row {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  padding: 2px 0;
}
.detail-agent-dim {
  color: #8896ab;
  min-width: 50px;
}
.detail-agent-score-val {
  color: #52c41a;
  font-weight: 600;
  min-width: 24px;
}
.detail-agent-comment {
  flex: 1;
  color: #5a6577;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: help;
  font-size: 10px;
}
.detail-quote {
  margin-bottom: 8px;
  padding: 8px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
}
.detail-quote:last-child { margin-bottom: 0; }
.detail-quote-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 4px;
}
.detail-quote-agent {
  font-size: 10px;
  font-weight: 600;
  color: #4f9cf9;
}
.detail-quote-turn {
  font-size: 9px;
  color: #8896ab;
  background: #edf0f4;
  padding: 1px 5px;
  border-radius: 3px;
}
.detail-quote-content {
  font-size: 11px;
  color: #5a6577;
  line-height: 1.5;
  white-space: pre-wrap;
}
.detail-abstraction {
  padding: 4px 6px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  font-size: 11px;
  color: #5a6577;
  margin-bottom: 4px;
}
.detail-discarded {
  font-size: 11px;
  color: #ff4d4f;
  font-weight: 600;
}
</style>
