<template>
  <div class="graph-detail-view">
    <!-- 左侧：图谱展示区 -->
    <div class="graph-section">
      <div class="section-header">
        <span class="section-title">知识图谱</span>
        <div class="header-actions">
          <button
            class="action-btn btn-export"
            :disabled="sessionStore.status !== 'done'"
            :title="sessionStore.status !== 'done' ? '仅会话结束后可导出' : '导出当前图谱为JSON文件'"
            @click="handleExportGraph"
          >💾 保存图谱</button>
          <label
            class="action-btn btn-import"
            title="从本地加载知识图谱"
          >
            📂 加载图谱
            <input
              type="file"
              accept=".json"
              ref="fileInputRef"
              @change="handleFileSelected($event)"
            />
          </label>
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
      <div v-show="viewMode === 'graph'" class="graph-container" ref="containerRef"></div>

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
            @select="handleNodeSelect"
          />
        </div>
      </div>
    </div>

    <!-- 右侧：节点详情面板 -->
    <NodeDetailPanel 
      :node="selectedNode"
      @close="selectedNode = null"
    />
  </div>
</template>

<script setup>
import { ref, watch, onMounted, onUnmounted, computed, nextTick } from 'vue'
import { useGraphStore } from '../stores/graph.js'
import { useSessionStore } from '../stores/session.js'
import { configApi } from '../api/index.js'
import TreeNode from '../components/TreeNode.vue'
import NodeDetailPanel from '../components/NodeDetailPanel.vue'

const graphStore = useGraphStore()
const sessionStore = useSessionStore()
const containerRef = ref(null)
const selectedNode = ref(null)
const viewMode = ref('graph') // 'graph' | 'tree'
const fileInputRef = ref(null)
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

function handleNodeSelect(node) {
  selectedNode.value = node
}

async function initGraph() {
  if (!containerRef.value) return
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
    console.error('[GraphDetailView] Init failed:', err)
  }
}

async function updateGraph(data) {
  if (!graphInstance) return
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
    console.error('[GraphDetailView] Update failed:', err)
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
  if (newMode === 'graph' && graphInstance) {
    await nextTick()
    await new Promise(r => setTimeout(r, 300))
    
    try {
      // 销毁旧实例并重新初始化
      await graphInstance.destroy()
      graphInstance = null
      await initGraph()
      
      // 重新填充数据
      if (graphStore.nodes.length > 0) {
        await updateGraph({ nodes: graphStore.nodes, edges: graphStore.edges })
      }
    } catch (e) {
      console.error('[GraphDetailView] Re-initialization failed:', e)
    }
  }
})

onMounted(async () => {
  // 如果有活跃的 session，加载已有图谱
  if (sessionStore.sessionId) {
    await graphStore.loadGraph()
  }
  await initGraph()
  // 初始化后填充已有数据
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

// ──── 保存/加载图谱 ────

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
    console.error('Export graph failed:', e)
    alert('导出图谱失败: ' + (e.message || e))
  }
}

function handleFileSelected(event) {
  const file = event.target.files?.[0]
  if (!file) return
  // 重置 input 以便重复选择同一文件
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
    // 重置前端会话状态
    sessionStore.reset()
    // 重新加载图谱数据并刷新视图
    await graphStore.loadGraph()
    if (graphInstance) {
      await updateGraph({ nodes: graphStore.nodes, edges: graphStore.edges })
    }
  } catch (e) {
    console.error('Import graph failed:', e)
    alert('加载图谱失败: ' + (e.message || e))
  }
}
</script>

<style scoped>
.graph-detail-view {
  display: grid;
  grid-template-columns: 1fr 400px;
  height: 100%;
  background: #ffffff;
  overflow: hidden;
}

.graph-section {
  display: flex;
  flex-direction: column;
  border-right: 1px solid #e2e6ec;
  overflow: hidden;
}

.section-header {
  display: flex;
  align-items: center;
  padding: 12px 16px;
  border-bottom: 1px solid #e2e6ec;
  flex-shrink: 0;
  gap: 12px;
  background: #f7f8fa;
}

.section-title {
  font-size: 13px;
  font-weight: 600;
  color: #1a202c;
  text-transform: uppercase;
  letter-spacing: 1px;
}

.header-actions {
  display: flex;
  gap: 6px;
  margin-left: auto;
}

.action-btn {
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  padding: 4px 10px;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
  white-space: nowrap;
}

.btn-export {
  background: linear-gradient(135deg, #60a5fa, #3b82f6);
  color: #ffffff;
  border-color: #93c5fd;
}
.btn-export:hover:not(:disabled) {
  background: linear-gradient(135deg, #93c5fd, #60a5fa);
}
.btn-export:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.btn-import {
  background: linear-gradient(135deg, #a78bfa, #8b5cf6);
  color: #ffffff;
  border-color: #c4b5fd;
  position: relative;
  overflow: hidden;
  display: inline-flex;
  align-items: center;
}
.btn-import:hover {
  background: linear-gradient(135deg, #c4b5fd, #a78bfa);
}
.btn-import input[type="file"] {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
}

.view-toggle {
  display: flex;
  gap: 4px;
  margin-left: auto;
}

.toggle-btn {
  background: transparent;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  padding: 4px 12px;
  font-size: 12px;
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
</style>
